"""AI 分组与补全。

输入是程序已经解析好的 API，AI 只负责：
- 给没有匹配到分组的 API 选分组（已有分组，或提议新分组）
- 补全缺失的名称、描述和示例

路径、方法、参数、返回值结构等由程序解析的内容，AI 不能修改。
"""

import json
from dataclasses import dataclass, field
from typing import Any

from apihub.catalog.content import ApiContent
from apihub.llm.client import Llm, LlmError, LlmNotConfigured

BATCH_SIZE = 20
MAX_GROUP_NAME = 100

SYSTEM_PROMPT = """你是公司内部 API 管理平台的文档整理助手。
你会收到一个业务系统的若干 HTTP API，需要：
1. 为每个 API 选择分组：优先使用 existing_groups 中最合适的一个；都不合适时给出一个简短的中文新分组名（2 到 8 个字）。
2. 只补全 needs 中列出的内容：
   - name：简短的中文名称，例如“查询订单”
   - description：一两句中文描述，说明接口做什么
   - request_example：符合请求体 schema 的示例 JSON
   - response_examples：对象，键是状态码，值是符合该返回值 schema 的示例 JSON
不要编造 needs 以外的内容。只输出 JSON，格式：
{"apis": [{"index": 0, "group": "分组名", "name": "...", "description": "...",
"request_example": {...}, "response_examples": {"200": {...}}}]}"""


@dataclass
class CurationItem:
    """一个待整理的 API。"""

    content: ApiContent
    group_hint: str | None
    # 已确定的分组（文档里的 tag 匹配到了已有分组）
    group_name: str | None = None
    proposed_group: str | None = None
    ai_fields: set[str] = field(default_factory=set)


def _needs(c: ApiContent) -> list[str]:
    needs = []
    if c.name == f"{c.method} {c.path}":
        needs.append("name")
    if not c.description.strip():
        needs.append("description")
    if c.request_body is not None and c.request_body.example is None:
        needs.append("request_example")
    if any(r.example is None and (r.schema_ or r.content_type) for r in c.responses):
        needs.append("response_examples")
    return needs


def _describe(index: int, item: CurationItem) -> dict[str, Any]:
    c = item.content
    entry: dict[str, Any] = {
        "index": index,
        "method": c.method,
        "path": c.path,
        "name": c.name,
        "description": c.description,
        "tag": item.group_hint,
        "parameters": [p.name for p in c.parameters],
        "needs": _needs(c),
    }
    if item.group_name:
        entry["group"] = item.group_name
    if c.request_body is not None and c.request_body.schema_:
        entry["request_schema"] = c.request_body.schema_
    schemas = {r.status: r.schema_ for r in c.responses if r.schema_}
    if schemas:
        entry["response_schemas"] = schemas
    return entry


def build_user_prompt(system_name: str, groups: list[str], batch: list[tuple[int, CurationItem]]) -> str:
    payload = {
        "system": system_name,
        "existing_groups": groups,
        "apis": [_describe(i, item) for i, item in batch],
    }
    return "请整理下面这些 API。\n输入：" + json.dumps(payload, ensure_ascii=False)


def _apply(item: CurationItem, reply: dict[str, Any], groups: set[str]) -> None:
    c = item.content
    needs = set(_needs(c))
    if item.group_name is None:
        group = reply.get("group")
        if isinstance(group, str) and group.strip():
            group = group.strip()[:MAX_GROUP_NAME]
            if group in groups:
                item.group_name = group
            else:
                item.proposed_group = group
    name = reply.get("name")
    if "name" in needs and isinstance(name, str) and name.strip():
        c.name = name.strip()[:200]
        item.ai_fields.add("name")
    description = reply.get("description")
    if "description" in needs and isinstance(description, str) and description.strip():
        c.description = description.strip()
        item.ai_fields.add("description")
    example = reply.get("request_example")
    if "request_example" in needs and c.request_body is not None and example is not None:
        c.request_body.example = example
        item.ai_fields.add("request_body")
    examples = reply.get("response_examples")
    if "response_examples" in needs and isinstance(examples, dict):
        for r in c.responses:
            if r.example is None and r.status in examples and examples[r.status] is not None:
                r.example = examples[r.status]
                item.ai_fields.add("responses")


def curate(llm: Llm, system_name: str, groups: list[str], items: list[CurationItem]) -> list[str]:
    """就地修改 items，返回需要记在源文档上的提示（例如 AI 调用失败）。大模型未配置时什么也不做。"""
    if not items or not llm.is_configured("chat"):
        return []
    notes: list[str] = []
    group_set = set(groups)
    indexed = list(enumerate(items))
    for start in range(0, len(indexed), BATCH_SIZE):
        batch = indexed[start : start + BATCH_SIZE]
        try:
            reply = llm.chat_json(SYSTEM_PROMPT, build_user_prompt(system_name, groups, batch))
        except (LlmError, LlmNotConfigured) as e:
            notes.append(f"AI 整理失败，第 {start + 1}-{start + len(batch)} 个 API 按原样生成草稿：{e}")
            continue
        replies = reply.get("apis") if isinstance(reply, dict) else None
        if not isinstance(replies, list):
            notes.append(f"AI 返回的格式不对，第 {start + 1}-{start + len(batch)} 个 API 按原样生成草稿")
            continue
        by_index = {r["index"]: r for r in replies if isinstance(r, dict) and isinstance(r.get("index"), int)}
        for i, item in batch:
            if i in by_index:
                _apply(item, by_index[i], group_set)
    return notes
