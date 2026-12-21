from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from apihub.auth.current_user import SESSION_COOKIE, CurrentUser
from apihub.auth.passwords import hash_password, verify_password
from apihub.auth.sessions import create_session, end_all_sessions, end_session
from apihub.deps import AppSettings, DbSession
from apihub.models import User
from apihub.schemas import Password, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, response: Response, db: DbSession, settings: AppSettings) -> User:
    user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
    _issue_session(response, db, user, settings)
    return user


def _issue_session(response: Response, db: DbSession, user: User, settings: AppSettings) -> None:
    ttl = timedelta(hours=settings.session_ttl_hours)
    token = create_session(db, user, ttl)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(ttl.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        end_session(db, token)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Password


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChange, response: Response, user: CurrentUser, db: DbSession, settings: AppSettings
) -> None:
    """修改自己的密码。其他会话全部失效，当前会话换发新令牌。"""
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "原密码错误")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    end_all_sessions(db, user.id)
    _issue_session(response, db, user, settings)
