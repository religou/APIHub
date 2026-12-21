"""目录模块对外的写操作。

所有对已发布 API 的修改都经过这里：保证身份规则（ADR 0002），并为每次修改生成修订。
手工编辑和审核发布都调用这些函数。
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from apihub.catalog.changes import mark_changed
from apihub.catalog.content import ApiContent
from apihub.models import Api, Group, Revision, RevisionKind, System, User


def api_snapshot(api: Api) -> dict[str, Any]:
    return {
        "system_id": api.system_id,
        "group_id": api.group_id,
        "method": api.method,
        "path": api.path,
        "name": api.name,
        "description": api.description,
        **api.content,
        "ai_fields": list(api.ai_fields),
        "deprecated": api.deprecated,
    }


def content_of(api: Api) -> ApiContent:
    return ApiContent.model_validate(
        {"method": api.method, "path": api.path, "name": api.name, "description": api.description, **api.content}
    )


def find_by_identity(db: Session, system_id: int, method: str, path: str) -> Api | None:
    return db.execute(
        select(Api).where(Api.system_id == system_id, Api.method == method, Api.path == path)
    ).scalar_one_or_none()


def _ensure_identity_free(db: Session, system_id: int, content: ApiContent, exclude_id: int | None = None) -> None:
    existing = find_by_identity(db, system_id, content.method, content.path)
    if existing is not None and existing.id != exclude_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"该系统已有 {content.method} {content.path}，同一系统内方法加路径不能重复"
        )


def ensure_group_in_system(group: Group | None, system: System) -> Group:
    if group is None or group.system_id != system.id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "分组不属于该系统")
    return group


def _record(db: Session, api: Api, kind: RevisionKind, actor: User | None, source_document_id: int | None) -> None:
    db.add(
        Revision(
            api_id=api.id,
            kind=kind,
            actor_id=actor.id if actor else None,
            source_document_id=source_document_id,
            snapshot=api_snapshot(api),
        )
    )
    mark_changed(db, api.id)


def create_api(
    db: Session,
    system: System,
    group: Group,
    content: ApiContent,
    actor: User | None,
    *,
    ai_fields: list[str] | None = None,
    source_document_id: int | None = None,
) -> Api:
    ensure_group_in_system(group, system)
    _ensure_identity_free(db, system.id, content)
    api = Api(
        system_id=system.id,
        group_id=group.id,
        method=content.method,
        path=content.path,
        name=content.name,
        description=content.description,
        content=content.body(),
        ai_fields=sorted(set(ai_fields or [])),
        deprecated=False,
    )
    db.add(api)
    db.flush()
    _record(db, api, RevisionKind.created, actor, source_document_id)
    return api


def update_api(
    db: Session,
    api: Api,
    content: ApiContent,
    actor: User | None,
    *,
    ai_fields: list[str] | None = None,
    source_document_id: int | None = None,
) -> Api:
    """用新内容整体替换 API 的内容，生成一条修订。

    ai_fields 为 None 时表示人工编辑：内容发生变化的字段去掉 AI 生成标记。
    """
    _ensure_identity_free(db, api.system_id, content, exclude_id=api.id)
    before = content_of(api).snapshot()
    after = content.snapshot()
    if ai_fields is None:
        changed = {f for f in before if before[f] != after.get(f)}
        ai_fields = [f for f in api.ai_fields if f not in changed]
    api.method = content.method
    api.path = content.path
    api.name = content.name
    api.description = content.description
    api.content = content.body()
    api.ai_fields = sorted(set(ai_fields))
    db.flush()
    _record(db, api, RevisionKind.updated, actor, source_document_id)
    return api


def move_api(db: Session, api: Api, group: Group, actor: User) -> Api:
    if group.system_id != api.system_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "API 不能移动到其他系统的分组")
    if group.id == api.group_id:
        return api
    api.group_id = group.id
    db.flush()
    _record(db, api, RevisionKind.moved, actor, None)
    return api


def set_deprecated(db: Session, api: Api, deprecated: bool, actor: User | None) -> Api:
    if api.deprecated == deprecated:
        return api
    api.deprecated = deprecated
    db.flush()
    _record(db, api, RevisionKind.deprecated if deprecated else RevisionKind.undeprecated, actor, None)
    return api
