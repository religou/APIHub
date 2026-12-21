"""不指定系统上传时，由 AI 判断每个 API 属于哪个已有系统。

AI 不能新建系统：判断不出来，或给出的系统不存在时，该 API 进入未归属区。
"""

import json
from typing import Any

from apihub.llm.client import Llm, LlmError, LlmNotConfigured
from apihub.parsing.structured import ParsedApi

BATCH_SIZE = 30

SYSTEM_PROMPT = """你是公司内部 API 管理平台的助手，负责判断 API 的系统归属。
你会收到平台上已有的业务系统列表，以及若干 HTTP API。为每个 API 选择它所属的系统：
- 只能从 systems 中选择，名称必须完全一致；
- 拿不准时填 null，不要猜，也不要新造系统名。
只输出 JSON，格式：{"apis": [{"index": 0, "system": "订单系统"}]}"""


def _describe(index: int, parsed: ParsedApi) -> dict[str, Any]:
    c = parsed.content
    return {
        "index": index,
        "method": c.method,
        "path": c.path,
        "name": c.name,
        "description": c.description[:300],
        "tag": parsed.group_hint,
    }


def route_systems(llm: Llm, systems: list[str], apis: list[ParsedApi]) -> tuple[dict[int, str], list[str]]:
    """返回 (API 下标 → 系统名, 提示)。没有出现在结果里的 API 进入未归属区。"""
    if not apis or not systems or not llm.is_configured("chat"):
        return {}, []
    known = set(systems)
    routes: dict[int, str] = {}
    notes: list[str] = []
    indexed = list(enumerate(apis))
    for start in range(0, len(indexed), BATCH_SIZE):
        batch = indexed[start : start + BATCH_SIZE]
        payload = {"systems": systems, "apis": [_describe(i, p) for i, p in batch]}
        user = "请判断下面这些 API 的系统归属。\n输入：" + json.dumps(payload, ensure_ascii=False)
        try:
            reply = llm.chat_json(SYSTEM_PROMPT, user)
        except (LlmError, LlmNotConfigured) as e:
            notes.append(f"AI 判断系统归属失败，第 {start + 1}-{start + len(batch)} 个 API 进入未归属区：{e}")
            continue
        items = reply.get("apis") if isinstance(reply, dict) else None
        if not isinstance(items, list):
            notes.append(f"AI 返回的格式不对，第 {start + 1}-{start + len(batch)} 个 API 进入未归属区")
            continue
        batch_indexes = {i for i, _ in batch}
        for item in items:
            if not isinstance(item, dict):
                continue
            index, system = item.get("index"), item.get("system")
            if isinstance(index, int) and index in batch_indexes and isinstance(system, str) and system in known:
                routes[index] = system
    return routes, notes
