"""草稿与审核。草稿通过审核后由目录模块发布，并生成关联源文档的修订。"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from apihub.auth.current_user import CurrentUser, PlatformAdmin
from apihub.auth.permissions import can_manage_system, ensure_not_viewer
from apihub.catalog import service
from apihub.catalog.content import CONTENT_FIELDS, ApiContent
from apihub.catalog.systems import get_system
from apihub.deps import DbSession
from apihub.documents.processing import supersede_pending
from apihub.models import Api, Draft, DraftKind, DraftStatus, Group, Role, SourceDocument, User, system_owners
from apihub.schemas import ActorOut, Ref

router = APIRouter(prefix="/drafts", tags=["drafts"])


class DraftOut(BaseModel):
    id: int
    document_id: int
    system: Ref | None
    group: Ref | None
    proposed_group: str | None
    api_id: int | None
    kind: DraftKind
    method: str
    path: str
    name: str
    content: dict[str, Any]
    ai_fields: list[str]
    status: DraftStatus
    reject_reason: str | None
    reviewer: ActorOut | None
    reviewed_at: datetime | None
    created_at: datetime
    # 更新类草稿对应的当前已发布内容
    current: dict[str, Any] | None
    can_review: bool


class ApproveIn(BaseModel):
    group_id: int | None = None
    # 审核人修改后的内容，不传表示按草稿原样发布
    content: ApiContent | None = None


class BatchApproveIn(BaseModel):
    draft_ids: list[int] = Field(min_length=1, max_length=200)
    group_id: int | None = None


class BatchResult(BaseModel):
    draft_id: int
    ok: bool
    api_id: int | None
    error: str | None


class AssignIn(BaseModel):
    system_id: int


class RejectIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ReviewResult(BaseModel):
    draft_id: int
    status: DraftStatus
    api_id: int | None


def can_review(user: User, draft: Draft) -> bool:
    return draft.system is not None and can_manage_system(user, draft.system)


def can_see(user: User, draft: Draft) -> bool:
    if user.role == Role.platform_admin:
        return True
    return can_review(user, draft) or (draft.document.uploader_id == user.id)


def draft_out(db: DbSession, draft: Draft, user: User) -> DraftOut:
    current = None
    if draft.api_id is not None:
        api = db.get(Api, draft.api_id)
        if api is not None:
            current = service.content_of(api).snapshot()
    return DraftOut(
        id=draft.id,
        document_id=draft.source_document_id,
        system=Ref.model_validate(draft.system) if draft.system else None,
        group=Ref.model_validate(draft.group) if draft.group else None,
        proposed_group=draft.proposed_group,
        api_id=draft.api_id,
        kind=draft.kind,
        method=draft.method,
        path=draft.path,
        name=str(draft.content.get("name", "")),
        content=draft.content,
        ai_fields=list(draft.ai_fields),
        status=draft.status,
        reject_reason=draft.reject_reason,
        reviewer=ActorOut.model_validate(draft.reviewer) if draft.reviewer else None,
        reviewed_at=draft.reviewed_at,
        created_at=draft.created_at,
        current=current,
        can_review=can_review(user, draft),
    )


def _get(db: DbSession, draft_id: int, user: User) -> Draft:
    ensure_not_viewer(user)
    draft = db.get(Draft, draft_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "草稿不存在")
    if not can_see(user, draft):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不能查看这个草稿")
    return draft


def _reviewable(db: DbSession, draft_id: int, user: User) -> Draft:
    draft = _get(db, draft_id, user)
    if not can_review(user, draft):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该系统的负责人")
    if draft.status != DraftStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "草稿已经审核过了")
    return draft


@router.get("", response_model=list[DraftOut])
def list_drafts(
    db: DbSession,
    user: CurrentUser,
    document_id: int | None = None,
    system_id: int | None = None,
    status: DraftStatus | None = None,
    unassigned: bool = False,
) -> list[DraftOut]:
    ensure_not_viewer(user)
    if unassigned and user.role != Role.platform_admin:
        # 未归属区只有平台管理员能处理
        return []
    q = (
        select(Draft)
        .join(SourceDocument, SourceDocument.id == Draft.source_document_id)
        .options(selectinload(Draft.system), selectinload(Draft.group), selectinload(Draft.reviewer))
        .order_by(Draft.id)
    )
    if document_id is not None:
        q = q.where(Draft.source_document_id == document_id)
    if system_id is not None:
        q = q.where(Draft.system_id == system_id)
    if unassigned:
        q = q.where(Draft.system_id.is_(None), Draft.status == DraftStatus.pending)
    if status is not None:
        q = q.where(Draft.status == status)
    if user.role != Role.platform_admin:
        managed = select(system_owners.c.system_id).where(system_owners.c.user_id == user.id)
        q = q.where(or_(Draft.system_id.in_(managed), SourceDocument.uploader_id == user.id))
    return [draft_out(db, d, user) for d in db.execute(q).scalars()]


@router.get("/{draft_id}", response_model=DraftOut)
def read_draft(draft_id: int, db: DbSession, user: CurrentUser) -> DraftOut:
    return draft_out(db, _get(db, draft_id, user), user)


def publish(
    db: DbSession,
    draft: Draft,
    user: User,
    group_id: int | None,
    edited: ApiContent | None = None,
    *,
    move_existing: bool = True,
) -> Api:
    """把草稿内容发布为 API：已有同一身份的 API 就更新它，否则新建。

    edited 是审核人修改后的内容；被修改的字段去掉 AI 生成标记。
    """
    system = draft.system
    if system is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "草稿还没有归属系统")
    original = ApiContent.model_validate(draft.content)
    content = edited or original
    ai_fields = set(draft.ai_fields)
    if edited is not None:
        before, after = original.snapshot(), edited.snapshot()
        ai_fields -= {f for f in CONTENT_FIELDS if before.get(f) != after.get(f)}
    group = None
    if group_id is not None:
        group = service.ensure_group_in_system(db.get(Group, group_id), system)
    target = db.get(Api, draft.api_id) if draft.api_id is not None else None
    if target is None or target.system_id != system.id:
        target = service.find_by_identity(db, system.id, content.method, content.path)
    source = draft.source_document_id
    if target is not None:
        service.update_api(db, target, content, user, ai_fields=sorted(ai_fields), source_document_id=source)
        if group is not None and move_existing:
            service.move_api(db, target, group, user)
        return target
    group = group or draft.group or _proposed_group(db, draft)
    if group is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "请为新 API 选择分组")
    return service.create_api(db, system, group, content, user, ai_fields=sorted(ai_fields), source_document_id=source)


def _proposed_group(db: DbSession, draft: Draft) -> Group | None:
    """草稿上 AI 提议的新分组：审核通过时创建；同名分组已存在时直接使用。"""
    if not draft.proposed_group or draft.system_id is None:
        return None
    existing = db.execute(
        select(Group).where(Group.system_id == draft.system_id, Group.name == draft.proposed_group)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    group = Group(system_id=draft.system_id, name=draft.proposed_group)
    db.add(group)
    db.flush()
    return group


def _mark_approved(draft: Draft, api: Api, user: User) -> None:
    draft.status = DraftStatus.approved
    draft.api_id = api.id
    draft.reviewer_id = user.id
    draft.reviewed_at = datetime.now()


@router.post("/{draft_id}/approve", response_model=ReviewResult)
def approve(draft_id: int, body: ApproveIn, db: DbSession, user: CurrentUser) -> ReviewResult:
    draft = _reviewable(db, draft_id, user)
    api = publish(db, draft, user, body.group_id, body.content)
    _mark_approved(draft, api, user)
    db.commit()
    return ReviewResult(draft_id=draft.id, status=draft.status, api_id=api.id)


@router.post("/batch-approve", response_model=list[BatchResult])
def batch_approve(body: BatchApproveIn, db: DbSession, user: CurrentUser) -> list[BatchResult]:
    """逐个通过草稿。单个失败不影响其他草稿；group_id 只用于还没有分组的新增类草稿。"""
    ensure_not_viewer(user)
    results: list[BatchResult] = []
    for draft_id in dict.fromkeys(body.draft_ids):
        try:
            with db.begin_nested():
                draft = _reviewable(db, draft_id, user)
                api = publish(db, draft, user, body.group_id, move_existing=False)
                _mark_approved(draft, api, user)
            results.append(BatchResult(draft_id=draft_id, ok=True, api_id=api.id, error=None))
        except HTTPException as e:
            results.append(BatchResult(draft_id=draft_id, ok=False, api_id=None, error=str(e.detail)))
    db.commit()
    return results


@router.post("/{draft_id}/assign", response_model=DraftOut)
def assign(draft_id: int, body: AssignIn, db: DbSession, user: PlatformAdmin) -> DraftOut:
    """给未归属的草稿指定系统。之后草稿进入该系统的审核队列，并按身份规则重新判断新增还是更新。"""
    draft = _get(db, draft_id, user)
    if draft.system_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "草稿已经有归属系统了")
    if draft.status != DraftStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "草稿已经审核过了")
    system = get_system(db, body.system_id)
    supersede_pending(db, system.id, draft.method, draft.path)
    api = service.find_by_identity(db, system.id, draft.method, draft.path)
    draft.system_id = system.id
    draft.group_id = None
    draft.api_id = api.id if api else None
    draft.kind = DraftKind.update if api else DraftKind.new
    db.commit()
    db.refresh(draft)
    return draft_out(db, draft, user)


@router.post("/{draft_id}/reject", response_model=ReviewResult)
def reject(draft_id: int, body: RejectIn, db: DbSession, user: CurrentUser) -> ReviewResult:
    draft = _reviewable(db, draft_id, user)
    draft.status = DraftStatus.rejected
    draft.reject_reason = body.reason
    draft.reviewer_id = user.id
    draft.reviewed_at = datetime.now()
    db.commit()
    return ReviewResult(draft_id=draft.id, status=draft.status, api_id=draft.api_id)
