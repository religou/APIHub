"""把已发布的 API 导出为 OpenAPI 3.0（JSON/YAML）或 Markdown。"""

import json
import re
from enum import StrEnum
from typing import Any
from urllib.parse import quote

import yaml
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from apihub.auth.current_user import CurrentUser
from apihub.deps import DbSession
from apihub.models import Api, Group, System

router = APIRouter(tags=["export"])

OPENAPI_VERSION = "3.0.3"


class Scope(StrEnum):
    api = "api"
    group = "group"
    system = "system"


class Format(StrEnum):
    openapi_json = "openapi-json"
    openapi_yaml = "openapi-yaml"
    markdown = "markdown"


def _collect(db: Session, scope: Scope, id_: int, include_deprecated: bool) -> tuple[str, list[Api]]:
    """返回导出标题和要导出的 API。"""
    q = select(Api).options(joinedload(Api.system), joinedload(Api.group))
    if scope == Scope.api:
        api = db.execute(q.where(Api.id == id_)).scalar_one_or_none()
        if api is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "API 不存在")
        # 直接导出单个 API 时，不论是否废弃都导出
        return f"{api.system.name} - {api.name}", [api]
    if scope == Scope.group:
        group = db.get(Group, id_)
        if group is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "分组不存在")
        title = f"{group.system.name} - {group.name}"
        q = q.where(Api.group_id == id_)
    else:
        system = db.get(System, id_)
        if system is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "系统不存在")
        title = system.name
        q = q.where(Api.system_id == id_)
    if not include_deprecated:
        q = q.where(Api.deprecated.is_(False))
    return title, list(db.execute(q.order_by(Api.group_id, Api.path, Api.method)).scalars())


# ---------- OpenAPI ----------


def _media(content_type: str | None, schema: Any, example: Any) -> dict[str, Any]:
    media: dict[str, Any] = {}
    if schema:
        media["schema"] = schema
    if example is not None:
        media["example"] = example
    return {content_type or "application/json": media}


def _operation(api: Api) -> dict[str, Any]:
    c = api.content
    op: dict[str, Any] = {"summary": api.name, "tags": [api.group.name], "operationId": f"api_{api.id}"}
    if api.description:
        op["description"] = api.description
    # OpenAPI 要求路径参数与路径模板一一对应：丢掉模板里没有的，补上没声明的
    template_vars = re.findall(r"{([^}/]+)}", api.path)
    declared = [p for p in c.get("parameters", []) if p["location"] != "path" or p["name"] in template_vars]
    declared_path = {p["name"] for p in declared if p["location"] == "path"}
    declared += [
        {"name": v, "location": "path", "required": True, "type": "string", "description": ""}
        for v in template_vars
        if v not in declared_path
    ]
    params = []
    for p in declared:
        param: dict[str, Any] = {
            "name": p["name"],
            "in": p["location"],
            # OpenAPI 要求路径参数必须 required
            "required": True if p["location"] == "path" else bool(p.get("required")),
            "schema": {"type": p.get("type") or "string"},
        }
        if p.get("description"):
            param["description"] = p["description"]
        params.append(param)
    if params:
        op["parameters"] = params
    body = c.get("request_body")
    if body:
        op["requestBody"] = {
            "description": body.get("description") or "",
            "content": _media(body.get("content_type"), body.get("schema"), body.get("example")),
        }
    responses: dict[str, Any] = {}
    for r in c.get("responses", []):
        entry: dict[str, Any] = {"description": r.get("description") or ""}
        if r.get("content_type") or r.get("schema") or r.get("example") is not None:
            entry["content"] = _media(r.get("content_type"), r.get("schema"), r.get("example"))
        responses[str(r["status"])] = entry
    op["responses"] = responses or {"default": {"description": ""}}
    if c.get("error_codes"):
        op["x-error-codes"] = c["error_codes"]
    if api.deprecated:
        op["deprecated"] = True
    return op


def to_openapi(title: str, apis: list[Api]) -> dict[str, Any]:
    paths: dict[str, dict[str, Any]] = {}
    for api in apis:
        paths.setdefault(api.path, {})[api.method.lower()] = _operation(api)
    tags = sorted({api.group.name for api in apis})
    return {
        "openapi": OPENAPI_VERSION,
        "info": {"title": title, "version": "1.0.0"},
        "tags": [{"name": t} for t in tags],
        "paths": paths,
    }


# ---------- Markdown ----------


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _code_block(value: Any) -> list[str]:
    return ["```json", json.dumps(value, ensure_ascii=False, indent=2), "```"]


def _api_markdown(api: Api) -> list[str]:
    c = api.content
    lines = [f"### {api.name}", "", f"`{api.method} {api.path}`" + ("（已废弃）" if api.deprecated else ""), ""]
    if api.description:
        lines += [api.description, ""]
    if c.get("parameters"):
        lines += ["**请求参数**", "", "| 参数名 | 位置 | 类型 | 必填 | 说明 |", "| --- | --- | --- | --- | --- |"]
        for p in c["parameters"]:
            req = "是" if p.get("required") else "否"
            lines.append(
                f"| {_cell(p['name'])} | {_cell(p['location'])} | {_cell(p.get('type'))} | {req} "
                f"| {_cell(p.get('description'))} |"
            )
        lines.append("")
    body = c.get("request_body")
    if body:
        lines += [f"**请求体**（{body.get('content_type') or 'application/json'}）", ""]
        if body.get("description"):
            lines += [body["description"], ""]
        if body.get("schema"):
            lines += _code_block(body["schema"]) + [""]
        if body.get("example") is not None:
            lines += ["示例：", ""] + _code_block(body["example"]) + [""]
    if c.get("responses"):
        lines += ["**返回值**", ""]
        for r in c["responses"]:
            lines += [f"- `{r['status']}` {r.get('description') or ''}"]
            if r.get("example") is not None:
                lines += [""] + _code_block(r["example"])
        lines.append("")
    if c.get("error_codes"):
        lines += ["**错误码**", "", "| 错误码 | 错误信息 | 说明 |", "| --- | --- | --- |"]
        for e in c["error_codes"]:
            lines.append(f"| {_cell(e['code'])} | {_cell(e.get('message'))} | {_cell(e.get('description'))} |")
        lines.append("")
    return lines


def to_markdown(title: str, apis: list[Api]) -> str:
    lines = [f"# {title}", ""]
    current_group: int | None = None
    for api in apis:
        if api.group_id != current_group:
            current_group = api.group_id
            lines += [f"## {api.group.name}", ""]
        lines += _api_markdown(api)
    return "\n".join(lines).rstrip() + "\n"


# ---------- 接口 ----------


@router.get("/export")
def export(
    db: DbSession,
    _: CurrentUser,
    scope: Scope,
    id: int,
    format: Format,
    include_deprecated: bool = Query(default=False),
) -> Response:
    title, apis = _collect(db, scope, id, include_deprecated)
    if format == Format.markdown:
        body, media_type, ext = to_markdown(title, apis).encode("utf-8"), "text/markdown; charset=utf-8", "md"
    else:
        doc = to_openapi(title, apis)
        if format == Format.openapi_json:
            body = json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")
            media_type, ext = "application/json", "json"
        else:
            body = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False).encode("utf-8")
            media_type, ext = "application/yaml", "yaml"
    filename = quote(f"{title}.{ext}")
    return Response(
        body,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename=\"export.{ext}\"; filename*=UTF-8''{filename}"},
    )
