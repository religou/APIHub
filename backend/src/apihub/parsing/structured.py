"""结构化规范解析：OpenAPI 3.x、Swagger 2.0、Postman Collection v2.1。

路径、方法、参数、返回值都由程序直接解析，不经过 AI。
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import ValidationError

from apihub.catalog.content import ApiContent

OPENAPI_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
PARAM_LOCATIONS = ("path", "query", "header", "cookie")
# 这些请求头由客户端自动处理，不当作接口参数
IGNORED_HEADERS = {"content-type", "accept", "content-length", "host", "user-agent"}
MAX_REF_DEPTH = 30


class DocumentFormatError(Exception):
    """整份文档无法解析。"""


@dataclass
class ParsedApi:
    content: ApiContent
    # 文档里的分组线索：OpenAPI 的第一个 tag，或 Postman 的顶层文件夹
    group_hint: str | None = None


@dataclass
class ParseResult:
    apis: list[ParsedApi] = field(default_factory=list)
    # 单个条目解析失败的说明
    errors: list[str] = field(default_factory=list)


def load_document(data: bytes) -> Any:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise DocumentFormatError("文件不是 UTF-8 编码的文本") from e
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise DocumentFormatError(f"文件既不是合法的 JSON，也不是合法的 YAML：{e}") from e


def detect(doc: Any) -> str | None:
    if not isinstance(doc, dict):
        return None
    if str(doc.get("openapi", "")).startswith("3"):
        return "openapi3"
    if str(doc.get("swagger", "")) == "2.0":
        return "swagger2"
    if isinstance(doc.get("info"), dict) and isinstance(doc.get("item"), list):
        return "postman"
    return None


def parse_structured(data: bytes) -> ParseResult:
    doc = load_document(data)
    kind = detect(doc)
    if kind == "openapi3":
        return _OpenApiParser(doc, swagger2=False).parse()
    if kind == "swagger2":
        return _OpenApiParser(doc, swagger2=True).parse()
    if kind == "postman":
        return _parse_postman(doc)
    raise DocumentFormatError("无法识别的文档结构：需要 OpenAPI 3.x、Swagger 2.0 或 Postman Collection v2.1")


def _build(raw: dict[str, Any], label: str, result: ParseResult, group_hint: str | None) -> None:
    raw["name"] = (raw.get("name") or label)[:200]
    try:
        result.apis.append(ParsedApi(ApiContent.model_validate(raw), group_hint))
    except (ValidationError, ValueError) as e:
        result.errors.append(f"{label}：{_short_error(e)}")


def _short_error(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "；".join(f"{'.'.join(str(p) for p in err['loc'])} {err['msg']}" for err in e.errors()[:3])
    return str(e)


# ---------- OpenAPI / Swagger ----------


class _OpenApiParser:
    def __init__(self, doc: dict[str, Any], *, swagger2: bool) -> None:
        self.doc = doc
        self.swagger2 = swagger2
        self.result = ParseResult()

    def resolve(self, node: Any, seen: tuple[str, ...] = ()) -> Any:
        """展开文档内部的 $ref。循环引用处截断为一个空对象。"""
        if len(seen) > MAX_REF_DEPTH:
            return {"type": "object"}
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                if ref in seen or not ref.startswith("#/"):
                    return {"type": "object"}
                target: Any = self.doc
                for part in ref[2:].split("/"):
                    part = part.replace("~1", "/").replace("~0", "~")
                    if not isinstance(target, dict) or part not in target:
                        return {"type": "object"}
                    target = target[part]
                return self.resolve(target, (*seen, ref))
            return {k: self.resolve(v, seen) for k, v in node.items()}
        if isinstance(node, list):
            return [self.resolve(v, seen) for v in node]
        return node

    def parse(self) -> ParseResult:
        paths = self.doc.get("paths")
        if not isinstance(paths, dict):
            raise DocumentFormatError("文档中没有 paths")
        base = ""
        if self.swagger2:
            base = str(self.doc.get("basePath") or "").rstrip("/")
        for path, item in paths.items():
            item = self.resolve(item)
            if not isinstance(item, dict):
                continue
            common = item.get("parameters") or []
            for method in OPENAPI_METHODS:
                op = item.get(method)
                if isinstance(op, dict):
                    self._operation(f"{base}{path}", method.upper(), op, common)
        return self.result

    def _operation(self, path: str, method: str, op: dict[str, Any], common: list[Any]) -> None:
        label = f"{method} {path}"
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for p in [*common, *(op.get("parameters") or [])]:
            if isinstance(p, dict) and "name" in p and "in" in p:
                merged[(p["in"], p["name"])] = p
        params = [p for p in merged.values() if p["in"] in PARAM_LOCATIONS]
        raw: dict[str, Any] = {
            "method": method,
            "path": path,
            "name": op.get("summary") or op.get("operationId") or label,
            "description": op.get("description") or "",
            "parameters": [self._parameter(p) for p in params],
            "request_body": self._swagger2_body(op, list(merged.values()))
            if self.swagger2
            else self._openapi3_body(op.get("requestBody")),
            "responses": [self._response(str(status), r, op) for status, r in (op.get("responses") or {}).items()],
            "error_codes": [e for e in op.get("x-error-codes") or [] if isinstance(e, dict)],
        }
        tags = op.get("tags") or []
        _build(raw, label, self.result, str(tags[0]) if tags else None)

    def _parameter(self, p: dict[str, Any]) -> dict[str, Any]:
        raw_schema = p.get("schema")
        schema: dict[str, Any] = raw_schema if isinstance(raw_schema, dict) else {}
        type_ = p.get("type") if self.swagger2 else schema.get("type")
        return {
            "name": str(p["name"]),
            "location": p["in"],
            "required": bool(p.get("required")) or p["in"] == "path",
            "type": str(type_ or "string"),
            "description": p.get("description") or "",
        }

    @staticmethod
    def _media(content: Any) -> tuple[str | None, Any, Any]:
        if not isinstance(content, dict) or not content:
            return None, None, None
        content_type = "application/json" if "application/json" in content else next(iter(content))
        media = content[content_type] or {}
        example = media.get("example")
        if example is None and isinstance(media.get("examples"), dict):
            first = next(iter(media["examples"].values()), None)
            example = first.get("value") if isinstance(first, dict) else None
        return content_type, media.get("schema"), example

    def _openapi3_body(self, body: Any) -> dict[str, Any] | None:
        if not isinstance(body, dict):
            return None
        content_type, schema, example = self._media(body.get("content"))
        return {
            "content_type": content_type or "application/json",
            "description": body.get("description") or "",
            "schema": schema,
            "example": example,
        }

    def _swagger2_body(self, op: dict[str, Any], params: list[dict[str, Any]]) -> dict[str, Any] | None:
        consumes = op.get("consumes") or self.doc.get("consumes") or []
        body = next((p for p in params if p["in"] == "body"), None)
        if body is not None:
            return {
                "content_type": consumes[0] if consumes else "application/json",
                "description": body.get("description") or "",
                "schema": body.get("schema"),
                "example": None,
            }
        form = [p for p in params if p["in"] == "formData"]
        if not form:
            return None
        has_file = any(p.get("type") == "file" for p in form)
        schema: dict[str, Any] = {
            "type": "object",
            "properties": {
                p["name"]: {"type": "string", "format": "binary"}
                if p.get("type") == "file"
                else {"type": p.get("type") or "string"}
                for p in form
            },
        }
        required = [p["name"] for p in form if p.get("required")]
        if required:
            schema["required"] = required
        default_type = "multipart/form-data" if has_file else "application/x-www-form-urlencoded"
        return {
            "content_type": consumes[0] if consumes else default_type,
            "description": "",
            "schema": schema,
            "example": None,
        }

    def _response(self, status: str, r: Any, op: dict[str, Any]) -> dict[str, Any]:
        r = r if isinstance(r, dict) else {}
        if self.swagger2:
            produces = op.get("produces") or self.doc.get("produces") or []
            examples = r.get("examples") if isinstance(r.get("examples"), dict) else {}
            example = next(iter(examples.values()), None) if examples else None
            schema = r.get("schema")
            content_type = (produces[0] if produces else "application/json") if schema or examples else None
        else:
            content_type, schema, example = self._media(r.get("content"))
        return {
            "status": status[:10],
            "description": r.get("description") or "",
            "content_type": content_type,
            "schema": schema,
            "example": example,
        }


# ---------- Postman ----------


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("content") or "")
    return str(value or "")


def _json_or_text(raw: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _postman_segment(seg: str) -> str:
    seg = re.sub(r"^:(\w+)$", r"{\1}", seg)
    return re.sub(r"\{\{(\w+)\}\}", r"{\1}", seg)


def _postman_path(url: Any) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    """返回 (路径, query 参数, 路径变量说明)。"""
    if isinstance(url, str):
        url = {"raw": url}
    if not isinstance(url, dict):
        return "/", [], {}
    segments = url.get("path")
    if isinstance(segments, str):
        segments = segments.split("/")
    if not isinstance(segments, list):
        raw = re.sub(r"^\{\{\w+\}\}", "", str(url.get("raw") or ""))
        split = urlsplit(raw if "://" in raw else f"http://host{raw if raw.startswith('/') else '/' + raw}")
        segments = split.path.split("/")
    path = "/" + "/".join(_postman_segment(str(s)) for s in segments if str(s))
    query = [
        {
            "name": str(q["key"]),
            "location": "query",
            "required": False,
            "type": "string",
            "description": _text(q.get("description")),
        }
        for q in url.get("query") or []
        if isinstance(q, dict) and q.get("key") and not q.get("disabled")
    ]
    variables = {
        str(v["key"]): _text(v.get("description"))
        for v in url.get("variable") or []
        if isinstance(v, dict) and v.get("key")
    }
    return path, query, variables


def _postman_body(req: dict[str, Any], headers: list[dict[str, Any]]) -> dict[str, Any] | None:
    body = req.get("body")
    if not isinstance(body, dict) or not body.get("mode"):
        return None
    mode = body["mode"]
    declared = next((str(h.get("value")) for h in headers if str(h.get("key", "")).lower() == "content-type"), None)
    if mode == "raw":
        language = ((body.get("options") or {}).get("raw") or {}).get("language")
        content_type = declared or ("application/json" if language in (None, "json") else "text/plain")
        return {
            "content_type": content_type,
            "description": "",
            "schema": None,
            "example": _json_or_text(body.get("raw")),
        }
    if mode in ("urlencoded", "formdata"):
        fields = [f for f in body.get(mode) or [] if isinstance(f, dict) and f.get("key") and not f.get("disabled")]
        schema = {
            "type": "object",
            "properties": {
                str(f["key"]): {"type": "string", "format": "binary"} if f.get("type") == "file" else {"type": "string"}
                for f in fields
            },
        }
        default = "application/x-www-form-urlencoded" if mode == "urlencoded" else "multipart/form-data"
        return {"content_type": declared or default, "description": "", "schema": schema, "example": None}
    return None


def _postman_items(items: list[Any], folder: str | None) -> list[tuple[dict[str, Any], str | None]]:
    out: list[tuple[dict[str, Any], str | None]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if isinstance(it.get("item"), list):
            out += _postman_items(it["item"], folder or str(it.get("name") or "") or None)
        elif "request" in it:
            out.append((it, folder))
    return out


def _parse_postman(doc: dict[str, Any]) -> ParseResult:
    result = ParseResult()
    for it, folder in _postman_items(doc["item"], None):
        req = it["request"]
        if isinstance(req, str):
            req = {"url": req, "method": "GET"}
        method = str(req.get("method") or "GET").upper()
        path, query, variables = _postman_path(req.get("url"))
        headers = [h for h in req.get("header") or [] if isinstance(h, dict) and not h.get("disabled")]
        path_params = [
            {
                "name": v,
                "location": "path",
                "required": True,
                "type": "string",
                "description": variables.get(v, ""),
            }
            for v in re.findall(r"{(\w+)}", path)
        ]
        header_params = [
            {
                "name": str(h["key"]),
                "location": "header",
                "required": False,
                "type": "string",
                "description": _text(h.get("description")),
            }
            for h in headers
            if h.get("key") and str(h["key"]).lower() not in IGNORED_HEADERS
        ]
        responses = []
        for r in it.get("response") or []:
            if not isinstance(r, dict):
                continue
            r_headers = [h for h in r.get("header") or [] if isinstance(h, dict)]
            content_type = next(
                (str(h.get("value")) for h in r_headers if str(h.get("key", "")).lower() == "content-type"), None
            )
            responses.append(
                {
                    "status": str(r.get("code") or "200"),
                    "description": str(r.get("name") or r.get("status") or ""),
                    "content_type": content_type,
                    "schema": None,
                    "example": _json_or_text(r.get("body")),
                }
            )
        raw = {
            "method": method,
            "path": path,
            "name": str(it.get("name") or ""),
            "description": _text(req.get("description")),
            "parameters": path_params + query + header_params,
            "request_body": _postman_body(req, headers),
            "responses": responses,
            "error_codes": [],
        }
        _build(raw, f"{method} {path}", result, folder)
    return result
