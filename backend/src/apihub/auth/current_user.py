"""当前用户的唯一来源。以后接入 SSO 时只需替换这里。"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from apihub.auth.sessions import user_for_token
from apihub.deps import DbSession
from apihub.models import Role, User

SESSION_COOKIE = "apihub_session"


def get_current_user(request: Request, db: DbSession) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    user = user_for_token(db, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "未登录")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_platform_admin(user: CurrentUser) -> User:
    if user.role != Role.platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "需要平台管理员权限")
    return user


PlatformAdmin = Annotated[User, Depends(require_platform_admin)]
