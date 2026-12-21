"""用 AI 从非结构化文本中提取 API 条目。

长文档按段落切成多段分别提取，再按身份规则（方法 + 路径）合并去重。
AI 的输出先校验结构，校验失败的条目记入提示，不影响其他条目。
"""

import json
from typing import Any

from pydantic import ValidationError

from apihub.catalog.content import ApiContent
from apihub.llm.client import Llm, LlmError, LlmNotConfigured
from apihub.parsing.structured import DocumentFormatError, ParsedApi, ParseResult

CHUNK_CHARS = 6000

SYSTEM_PROMPT = """你是公司内部 API 管理平台的文档提取助手。
你会收到一段接口文档的文本，需要从中提取所有 HTTP API。规则：
- 只提取文本中明确写出的内容，不要编造路径、参数、字段或错误码；文本里没有的字段留空。
- method 用大写，path 以 / 开头，路径参数写成 {name}。
- group 填 API 所在章节的标题（如果有）。
只输出 JSON，格式：
{"apis": [{"method": "GET", "path": "/orders/{id}", "name": "查询订单", "description": "...", "group": "订单",
"parameters": [{"name": "id", "location": "path", "required": true, "type": "string", "description": "订单号"}],
"request_body": {"content_type": "application/json", "description": "", "schema": null, "example": null},
"responses": [{"status": "200", "description": "", "content_type": "application/json", "schema": null, "example": {}}],
"error_codes": [{"code": "ORDER_NOT_FOUND", "message": "订单不存在", "description": ""}]}]}
location 只能是 path、query、header、cookie 之一；没有请求体时 request_body 为 null。"""


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """按段落切分，每段不超过 limit 个字符；单个段落过长时硬切。"""
    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        while len(block) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(block[:limit])
            block = block[limit:]
        if current and len(current) + len(block) + 2 > limit:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{block}" if current else block
    if current.strip():
        chunks.append(current)
    return [c for c in chunks if c.strip()]


def _short(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "；".join(f"{'.'.join(str(p) for p in err['loc'])} {err['msg']}" for err in e.errors()[:3])
    return str(e)


def _parse_item(raw: Any, label: str, result: ParseResult) -> ParsedApi | None:
    if not isinstance(raw, dict):
        result.errors.append(f"{label}：不是一个对象")
        return None
    data = {k: raw.get(k) for k in ApiContent.model_fields if k in raw and raw.get(k) is not None}
    data.setdefault("name", f"{raw.get('method', '')} {raw.get('path', '')}".strip() or "未命名接口")
    try:
        content = ApiContent.model_validate(data)
    except (ValidationError, ValueError) as e:
        result.errors.append(f"{label}（{raw.get('method', '?')} {raw.get('path', '?')}）：{_short(e)}")
        return None
    group = raw.get("group")
    return ParsedApi(content, str(group).strip()[:100] if isinstance(group, str) and group.strip() else None)


def extract_apis(llm: Llm, text: str) -> ParseResult:
    if not llm.is_configured("chat"):
        raise DocumentFormatError("整理 Word、PDF、Markdown 文档需要先配置对话模型")
    chunks = split_text(text)
    result = ParseResult()
    seen: set[tuple[str, str]] = set()
    for n, chunk in enumerate(chunks, start=1):
        user = "请从下面的文档片段中提取 API。\n输入：" + json.dumps(
            {"part": n, "total": len(chunks), "text": chunk}, ensure_ascii=False
        )
        try:
            reply = llm.chat_json(SYSTEM_PROMPT, user)
        except (LlmError, LlmNotConfigured) as e:
            raise DocumentFormatError(f"AI 提取失败：{e}") from e
        items = reply.get("apis") if isinstance(reply, dict) else None
        if not isinstance(items, list):
            result.errors.append(f"第 {n} 段：AI 返回的格式不对")
            continue
        for i, raw in enumerate(items, start=1):
            parsed = _parse_item(raw, f"第 {n} 段第 {i} 个条目", result)
            if parsed is None:
                continue
            key = (parsed.content.method, parsed.content.path)
            if key in seen:
                continue
            seen.add(key)
            result.apis.append(parsed)
    return result
