from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from apihub.auth.current_user import CurrentUser, PlatformAdmin
from apihub.auth.permissions import can_manage_system, ensure_can_manage_system
from apihub.catalog import usage
from apihub.deps import DbSession
from apihub.models import Api, Group, Role, System, User

router = APIRouter(tags=["systems"])

Name = Field(min_length=1, max_length=100)


class OwnerOut(BaseModel):
    id: int
    username: str
    display_name: str

    model_config = {"from_attributes": True}


class ApiSummary(BaseModel):
    id: int
    method: str
    path: str
    name: str
    deprecated: bool

    model_config = {"from_attributes": True}


class GroupOut(BaseModel):
    id: int
    system_id: int
    name: str
    apis: list[ApiSummary] = []

    model_config = {"from_attributes": True}


class SystemOut(BaseModel):
    id: int
    name: str
    description: str
    owners: list[OwnerOut]
    groups: list[GroupOut]
    can_manage: bool


class SystemCreate(BaseModel):
    name: str = Name
    description: str = ""
    owner_ids: list[int] = []


class SystemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    owner_ids: list[int] | None = None


class GroupIn(BaseModel):
    name: str = Name


def _out(system: System, user: User, apis_by_group: dict[int, list[Api]] | None = None) -> SystemOut:
    apis_by_group = apis_by_group or {}
    return SystemOut(
        id=system.id,
        name=system.name,
        description=system.description,
        owners=[OwnerOut.model_validate(o) for o in system.owners],
        groups=[
            GroupOut(
                id=g.id,
                system_id=g.system_id,
                name=g.name,
                apis=[ApiSummary.model_validate(a) for a in apis_by_group.get(g.id, [])],
            )
            for g in system.groups
        ],
        can_manage=can_manage_system(user, system),
    )


def get_system(db: DbSession, system_id: int) -> System:
    system = db.get(System, system_id)
    if system is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "系统不存在")
    return system


def get_group(db: DbSession, group_id: int) -> Group:
    group = db.get(Group, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "分组不存在")
    return group


def _owners(db: DbSession, owner_ids: list[int]) -> list[User]:
    users = list(db.execute(select(User).where(User.id.in_(set(owner_ids)))).scalars())
    if len(users) != len(set(owner_ids)) or any(u.role != Role.system_owner for u in users):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "系统负责人必须是角色为系统负责人的用户")
    return users


def _ensure_unique_name(db: DbSession, name: str, exclude_id: int | None = None) -> None:
    q = select(System.id).where(System.name == name)
    if exclude_id is not None:
        q = q.where(System.id != exclude_id)
    if db.execute(q).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "系统名称已存在")


@router.get("/systems", response_model=list[SystemOut])
def list_systems(db: DbSession, user: CurrentUser) -> list[SystemOut]:
    systems = db.execute(
        select(System).options(selectinload(System.owners), selectinload(System.groups)).order_by(System.id)
    ).scalars()
    apis_by_group: dict[int, list[Api]] = {}
    # 已废弃的 API 排在分组的最后
    for api in db.execute(select(Api).order_by(Api.deprecated, Api.path, Api.method)).scalars():
        apis_by_group.setdefault(api.group_id, []).append(api)
    return [_out(s, user, apis_by_group) for s in systems]


@router.post("/systems", response_model=SystemOut, status_code=status.HTTP_201_CREATED)
def create_system(body: SystemCreate, db: DbSession, user: PlatformAdmin) -> SystemOut:
    _ensure_unique_name(db, body.name)
    system = System(name=body.name, description=body.description, owners=_owners(db, body.owner_ids))
    db.add(system)
    db.commit()
    return _out(system, user)


@router.patch("/systems/{system_id}", response_model=SystemOut)
def update_system(system_id: int, body: SystemUpdate, db: DbSession, user: PlatformAdmin) -> SystemOut:
    system = get_system(db, system_id)
    if body.name is not None:
        _ensure_unique_name(db, body.name, exclude_id=system.id)
        system.name = body.name
    if body.description is not None:
        system.description = body.description
    if body.owner_ids is not None:
        system.owners = _owners(db, body.owner_ids)
    db.commit()
    return _out(system, user)


@router.delete("/systems/{system_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_system(system_id: int, db: DbSession, _: PlatformAdmin) -> None:
    system = get_system(db, system_id)
    if usage.system_has_apis(db, system.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "系统下还有 API，不能删除")
    db.delete(system)
    db.commit()


@router.post("/systems/{system_id}/groups", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def create_group(system_id: int, body: GroupIn, db: DbSession, user: CurrentUser) -> Group:
    system = get_system(db, system_id)
    ensure_can_manage_system(user, system)
    _ensure_unique_group(db, system.id, body.name)
    group = Group(system_id=system.id, name=body.name)
    db.add(group)
    db.commit()
    return group


@router.patch("/groups/{group_id}", response_model=GroupOut)
def rename_group(group_id: int, body: GroupIn, db: DbSession, user: CurrentUser) -> Group:
    group = get_group(db, group_id)
    ensure_can_manage_system(user, group.system)
    _ensure_unique_group(db, group.system_id, body.name, exclude_id=group.id)
    group.name = body.name
    db.commit()
    return group


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(group_id: int, db: DbSession, user: CurrentUser) -> None:
    group = get_group(db, group_id)
    ensure_can_manage_system(user, group.system)
    if usage.group_has_apis(db, group.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "分组下还有 API，请先把它们移到其他分组")
    db.delete(group)
    db.commit()


def _ensure_unique_group(db: DbSession, system_id: int, name: str, exclude_id: int | None = None) -> None:
    q = select(Group.id).where(Group.system_id == system_id, Group.name == name)
    if exclude_id is not None:
        q = q.where(Group.id != exclude_id)
    if db.execute(q).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "该系统下已有同名分组")
