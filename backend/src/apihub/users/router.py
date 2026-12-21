from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from apihub.auth.current_user import PlatformAdmin
from apihub.auth.passwords import hash_password
from apihub.auth.sessions import end_all_sessions
from apihub.deps import DbSession
from apihub.models import Role, User
from apihub.schemas import Password, UserOut

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^\S+$")
    display_name: str = Field(min_length=1, max_length=64)
    password: str = Password
    role: Role


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    role: Role | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: str = Password


def _get_user(db: DbSession, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: DbSession, _: PlatformAdmin) -> list[User]:
    return list(db.execute(select(User).order_by(User.id)).scalars())


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: DbSession, _: PlatformAdmin) -> User:
    if db.execute(select(User.id).where(User.username == body.username)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已存在")
    user = User(
        username=body.username,
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, db: DbSession, current: PlatformAdmin) -> User:
    user = _get_user(db, user_id)
    if user.id == current.id and (
        body.is_active is False or (body.role is not None and body.role != Role.platform_admin)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "不能停用自己或取消自己的平台管理员角色")
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    db.commit()
    if user.is_active is False:
        end_all_sessions(db, user.id)
    return user


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(user_id: int, body: PasswordReset, db: DbSession, _: PlatformAdmin) -> None:
    user = _get_user(db, user_id)
    user.password_hash = hash_password(body.password)
    db.commit()
    end_all_sessions(db, user.id)
