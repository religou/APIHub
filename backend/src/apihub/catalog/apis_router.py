from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from apihub.auth.current_user import CurrentUser
from apihub.auth.permissions import can_manage_system, ensure_can_manage_system
from apihub.catalog import service
from apihub.catalog.content import ApiContent
from apihub.catalog.systems import get_system
from apihub.deps import DbSession
from apihub.models import Api, Group, Revision

router = APIRouter(tags=["apis"])


class ApiIn(ApiContent):
    group_id: int


class Ref(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class ApiOut(BaseModel):
    id: int
    system: Ref
    group: Ref
    method: str
    path: str
    name: str
    description: str
    parameters: list[dict[str, Any]]
    request_body: dict[str, Any] | None
    responses: list[dict[str, Any]]
    error_codes: list[dict[str, Any]]
    ai_fields: list[str]
    deprecated: bool
    can_manage: bool
    updated_at: datetime


class ActorOut(BaseModel):
    id: int
    username: str
    display_name: str

    model_config = {"from_attributes": True}


class FieldChange(BaseModel):
    field: str
    before: Any
    after: Any


class RevisionOut(BaseModel):
    id: int
    kind: str
    actor: ActorOut | None
    source_document_id: int | None
    snapshot: dict[str, Any]
    changes: list[FieldChange]
    created_at: datetime


class MoveIn(BaseModel):
    group_id: int


class DeprecationIn(BaseModel):
    deprecated: bool


# 修订差异比较的字段，顺序即展示顺序
DIFF_FIELDS = (
    "method",
    "path",
    "name",
    "description",
    "parameters",
    "request_body",
    "responses",
    "error_codes",
    "group_id",
    "deprecated",
)


def _changes(before: dict[str, Any] | None, after: dict[str, Any]) -> list[FieldChange]:
    if before is None:
        return []
    return [
        FieldChange(field=f, before=before.get(f), after=after.get(f))
        for f in DIFF_FIELDS
        if before.get(f) != after.get(f)
    ]


def api_out(api: Api, user: CurrentUser) -> ApiOut:
    return ApiOut(
        id=api.id,
        system=Ref.model_validate(api.system),
        group=Ref.model_validate(api.group),
        method=api.method,
        path=api.path,
        name=api.name,
        description=api.description,
        parameters=api.content.get("parameters", []),
        request_body=api.content.get("request_body"),
        responses=api.content.get("responses", []),
        error_codes=api.content.get("error_codes", []),
        ai_fields=list(api.ai_fields),
        deprecated=api.deprecated,
        can_manage=can_manage_system(user, api.system),
        updated_at=api.updated_at,
    )


def get_api(db: DbSession, api_id: int) -> Api:
    api = db.get(Api, api_id)
    if api is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API 不存在")
    return api


@router.post("/systems/{system_id}/apis", response_model=ApiOut, status_code=status.HTTP_201_CREATED)
def create_api(system_id: int, body: ApiIn, db: DbSession, user: CurrentUser) -> ApiOut:
    system = get_system(db, system_id)
    ensure_can_manage_system(user, system)
    group = service.ensure_group_in_system(db.get(Group, body.group_id), system)
    api = service.create_api(db, system, group, ApiContent.model_validate(body.model_dump(by_alias=True)), user)
    db.commit()
    db.refresh(api)
    return api_out(api, user)


@router.get("/apis/{api_id}", response_model=ApiOut)
def read_api(api_id: int, db: DbSession, user: CurrentUser) -> ApiOut:
    return api_out(get_api(db, api_id), user)


@router.get("/apis/{api_id}/revisions", response_model=list[RevisionOut])
def list_revisions(api_id: int, db: DbSession, _: CurrentUser) -> list[RevisionOut]:
    get_api(db, api_id)
    revisions = list(db.execute(select(Revision).where(Revision.api_id == api_id).order_by(Revision.id)).scalars())
    out: list[RevisionOut] = []
    previous: dict[str, Any] | None = None
    for r in revisions:
        out.append(
            RevisionOut(
                id=r.id,
                kind=r.kind,
                actor=ActorOut.model_validate(r.actor) if r.actor else None,
                source_document_id=r.source_document_id,
                snapshot=r.snapshot,
                changes=_changes(previous, r.snapshot),
                created_at=r.created_at,
            )
        )
        previous = r.snapshot
    return out[::-1]


def _managed_api(db: DbSession, api_id: int, user: CurrentUser) -> Api:
    api = get_api(db, api_id)
    ensure_can_manage_system(user, api.system)
    return api


@router.put("/apis/{api_id}", response_model=ApiOut)
def edit_api(api_id: int, body: ApiContent, db: DbSession, user: CurrentUser) -> ApiOut:
    """手工编辑已发布的 API：立即生效并生成修订，不走审核。"""
    api = _managed_api(db, api_id, user)
    service.update_api(db, api, body, user)
    db.commit()
    db.refresh(api)
    return api_out(api, user)


@router.post("/apis/{api_id}/move", response_model=ApiOut)
def move_api(api_id: int, body: MoveIn, db: DbSession, user: CurrentUser) -> ApiOut:
    api = _managed_api(db, api_id, user)
    group = db.get(Group, body.group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "分组不存在")
    service.move_api(db, api, group, user)
    db.commit()
    db.refresh(api)
    return api_out(api, user)


@router.post("/apis/{api_id}/deprecation", response_model=ApiOut)
def set_deprecation(api_id: int, body: DeprecationIn, db: DbSession, user: CurrentUser) -> ApiOut:
    api = _managed_api(db, api_id, user)
    service.set_deprecated(db, api, body.deprecated, user)
    db.commit()
    db.refresh(api)
    return api_out(api, user)
