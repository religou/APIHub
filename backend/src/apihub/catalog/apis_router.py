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


class RevisionOut(BaseModel):
    id: int
    kind: str
    actor: ActorOut | None
    source_document_id: int | None
    snapshot: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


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
def list_revisions(api_id: int, db: DbSession, _: CurrentUser) -> list[Revision]:
    get_api(db, api_id)
    return list(
        db.execute(
            select(Revision).where(Revision.api_id == api_id).order_by(Revision.created_at.desc(), Revision.id.desc())
        ).scalars()
    )
