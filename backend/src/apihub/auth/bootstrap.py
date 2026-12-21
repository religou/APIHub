from sqlalchemy import select
from sqlalchemy.orm import Session

from apihub.auth.passwords import hash_password
from apihub.config import Settings
from apihub.models import Role, User


def ensure_initial_admin(db: Session, settings: Settings) -> None:
    """初始平台管理员只在不存在时创建，已存在时不做任何改动。"""
    if not settings.initial_admin_password:
        return
    exists = db.execute(
        select(User.id).where(User.username == settings.initial_admin_username)
    ).first()
    if exists:
        return
    db.add(
        User(
            username=settings.initial_admin_username,
            display_name="平台管理员",
            password_hash=hash_password(settings.initial_admin_password),
            role=Role.platform_admin,
        )
    )
    db.commit()
