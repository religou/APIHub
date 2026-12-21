"""按角色和系统负责关系判断权限。所有接口都通过这里检查。"""

from fastapi import HTTPException, status

from apihub.models import Role, System, User


def can_manage_system(user: User, system: System) -> bool:
    if user.role == Role.platform_admin:
        return True
    return user.role == Role.system_owner and any(o.id == user.id for o in system.owners)


def ensure_can_manage_system(user: User, system: System) -> None:
    if not can_manage_system(user, system):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该系统的负责人")


def ensure_not_viewer(user: User) -> None:
    if user.role == Role.viewer:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "查看者不能上传或审核")
