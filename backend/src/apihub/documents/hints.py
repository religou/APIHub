"""废弃提示。

上传者声明某份源文档是系统的完整文档后，如果文档里缺少该系统某个已发布、未废弃的 API，
就生成一条废弃提示。API 不会被自动废弃，也不会被删除，由系统负责人决定。
"""

from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from apihub.auth.current_user import CurrentUser
from apihub.auth.permissions import can_manage_system, ensure_not_viewer
from apihub.catalog import service
from apihub.deps import DbSession
from apihub.models import Api, DeprecationHint, HintStatus, Role, SourceDocument, system_owners
from apihub.parsing.structured import ParseResult
from apihub.schemas import ActorOut, Ref

router = APIRouter(prefix="/deprecation-hints", tags=["deprecation-hints"])


def create_hints(db: Session, doc: SourceDocument, result: ParseResult) -> int:
    """为完整文档生成废弃提示，返回新建的数量。同一个 API 已有待处理的提示时不重复生成。"""
    if not doc.is_complete or doc.system_id is None:
        return 0
    present = {(p.content.method, p.content.path) for p in result.apis}
    pending = set(
        db.execute(
            select(DeprecationHint.api_id)
            .join(Api, Api.id == DeprecationHint.api_id)
            .where(Api.system_id == doc.system_id, DeprecationHint.status == HintStatus.pending)
        ).scalars()
    )
    created = 0
    apis = db.execute(select(Api).where(Api.system_id == doc.system_id, Api.deprecated.is_(False))).scalars()
    for api in apis:
        if (api.method, api.path) in present or api.id in pending:
            continue
        db.add(DeprecationHint(api_id=api.id, source_document_id=doc.id, status=HintStatus.pending))
        created += 1
    return created


class HintApi(BaseModel):
    id: int
    method: str
    path: str
    name: str
    deprecated: bool

    model_config = {"from_attributes": True}


class HintOut(BaseModel):
    id: int
    api: HintApi
    system: Ref
    document_id: int
    status: HintStatus
    handled_by: ActorOut | None
    handled_at: datetime | None
    created_at: datetime
    can_handle: bool


def _out(hint: DeprecationHint, user: CurrentUser) -> HintOut:
    return HintOut(
        id=hint.id,
        api=HintApi.model_validate(hint.api),
        system=Ref.model_validate(hint.api.system),
        document_id=hint.source_document_id,
        status=hint.status,
        handled_by=ActorOut.model_validate(hint.handled_by) if hint.handled_by else None,
        handled_at=hint.handled_at,
        created_at=hint.created_at,
        can_handle=can_manage_system(user, hint.api.system),
    )


@router.get("", response_model=list[HintOut])
def list_hints(db: DbSession, user: CurrentUser, status: HintStatus | None = None) -> list[HintOut]:
    ensure_not_viewer(user)
    q = (
        select(DeprecationHint)
        .join(Api, Api.id == DeprecationHint.api_id)
        .options(joinedload(DeprecationHint.api).joinedload(Api.system), joinedload(DeprecationHint.handled_by))
        .order_by(DeprecationHint.id.desc())
    )
    if status is not None:
        q = q.where(DeprecationHint.status == status)
    if user.role != Role.platform_admin:
        managed = select(system_owners.c.system_id).where(system_owners.c.user_id == user.id)
        q = q.where(Api.system_id.in_(managed))
    return [_out(h, user) for h in db.execute(q).scalars()]


def _pending_hint(db: DbSession, hint_id: int, user: CurrentUser) -> DeprecationHint:
    ensure_not_viewer(user)
    hint = db.get(DeprecationHint, hint_id)
    if hint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "废弃提示不存在")
    if not can_manage_system(user, hint.api.system):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该系统的负责人")
    if hint.status != HintStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "这条提示已经处理过了")
    return hint


def _handle(db: DbSession, hint: DeprecationHint, user: CurrentUser, new_status: HintStatus) -> HintOut:
    hint.status = new_status
    hint.handled_by_id = user.id
    hint.handled_at = datetime.now()
    db.commit()
    db.refresh(hint)
    return _out(hint, user)


@router.post("/{hint_id}/accept", response_model=HintOut)
def accept(hint_id: int, db: DbSession, user: CurrentUser) -> HintOut:
    """采纳提示：把对应的 API 设为已废弃（生成修订）。"""
    hint = _pending_hint(db, hint_id, user)
    service.set_deprecated(db, hint.api, True, user)
    return _handle(db, hint, user, HintStatus.accepted)


@router.post("/{hint_id}/dismiss", response_model=HintOut)
def dismiss(hint_id: int, db: DbSession, user: CurrentUser) -> HintOut:
    hint = _pending_hint(db, hint_id, user)
    return _handle(db, hint, user, HintStatus.dismissed)
