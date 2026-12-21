"""AI 问答：基于已发布的 API 回答开发者的自然语言问题。

流程：问题（加上最近的追问上下文）向量化 → 检索候选 API → 交给对话模型作答 →
只保留候选集里的引用。服务端不保存对话。
"""

import json
import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from apihub.auth.current_user import CurrentUser, PlatformAdmin
from apihub.deps import AppSettings, DbSession
from apihub.llm.client import Llm, LlmError, LlmNotConfigured
from apihub.models import Api
from apihub.qa.index import ApiIndexer, VectorIndex
from apihub.schemas import Ref

router = APIRouter(prefix="/qa", tags=["qa"])

NOT_FOUND = "没有找到相关接口"
TOP_K = 8
CITATION = re.compile(r"\[\[(\d+)\]\]")

SYSTEM_PROMPT = """你是公司内部 API 管理平台的问答助手，帮助开发者找到并使用内部 API。
你只能根据 candidates 中给出的 API 回答，不能编造路径、参数或接口。
回答用中文，简洁说明应该调用哪个接口、怎么调用。引用某个 API 时写成 [[id]]，id 必须来自 candidates。
已废弃（deprecated 为 true）的 API 要提醒开发者不要再使用。
如果 candidates 里没有能回答问题的 API，answer 写“没有找到相关接口”，api_ids 为空。
只输出 JSON：{"answer": "...", "api_ids": [1, 2]}"""


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=4000)]


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    history: list[Turn] = Field(default_factory=list, max_length=20)


class Citation(BaseModel):
    id: int
    method: str
    path: str
    name: str
    deprecated: bool
    system: Ref
    group: Ref


class AskOut(BaseModel):
    answer: str
    citations: list[Citation]


class ReindexOut(BaseModel):
    indexed: int


def _llm(request: Request) -> Llm:
    llm: Llm = request.app.state.llm
    return llm


def _ensure_configured(llm: Llm) -> None:
    if not (llm.is_configured("chat") and llm.is_configured("embedding")):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "AI 问答未配置：需要平台管理员先配置对话模型和向量化模型"
        )


def _retrieval_text(body: AskIn) -> str:
    recent = [t.content for t in body.history if t.role == "user"][-2:]
    return "\n".join([*recent, body.question])


def _candidate(api: Api) -> dict[str, Any]:
    return {
        "id": api.id,
        "method": api.method,
        "path": api.path,
        "name": api.name,
        "description": api.description[:500],
        "system": api.system.name,
        "group": api.group.name,
        "deprecated": api.deprecated,
        "parameters": [p.get("name") for p in api.content.get("parameters", [])],
    }


def _citation(api: Api) -> Citation:
    return Citation(
        id=api.id,
        method=api.method,
        path=api.path,
        name=api.name,
        deprecated=api.deprecated,
        system=Ref.model_validate(api.system),
        group=Ref.model_validate(api.group),
    )


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, request: Request, db: DbSession, settings: AppSettings, _: CurrentUser) -> AskOut:
    llm = _llm(request)
    _ensure_configured(llm)
    index: VectorIndex = request.app.state.vector_index
    try:
        [vector] = llm.embed([_retrieval_text(body)])
        ids = index.search(vector, TOP_K, settings.qa_min_score)
    except (LlmError, LlmNotConfigured) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"向量化失败：{e}") from e
    if not ids:
        return AskOut(answer=NOT_FOUND, citations=[])
    found = {
        a.id: a
        for a in db.execute(
            select(Api).options(joinedload(Api.system), joinedload(Api.group)).where(Api.id.in_(ids))
        ).scalars()
    }
    candidates = [found[i] for i in ids if i in found]
    if not candidates:
        return AskOut(answer=NOT_FOUND, citations=[])
    payload = {
        "question": body.question,
        "history": [t.model_dump() for t in body.history],
        "candidates": [_candidate(a) for a in candidates],
    }
    try:
        reply = llm.chat_json(SYSTEM_PROMPT, "请回答开发者的问题。\n输入：" + json.dumps(payload, ensure_ascii=False))
    except (LlmError, LlmNotConfigured) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"对话模型调用失败：{e}") from e
    allowed = {a.id: a for a in candidates}
    answer = str(reply.get("answer") or "") if isinstance(reply, dict) else ""
    raw_ids = reply.get("api_ids") if isinstance(reply, dict) else None
    cited_ids = [i for i in raw_ids if isinstance(i, int)] if isinstance(raw_ids, list) else []
    cited_ids += [int(m) for m in CITATION.findall(answer)]
    # 只保留候选集里的引用，去重并保持顺序
    cited = [allowed[i] for i in dict.fromkeys(cited_ids) if i in allowed]
    answer = CITATION.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", answer).strip()
    if not cited or not answer:
        return AskOut(answer=NOT_FOUND, citations=[])
    return AskOut(answer=answer, citations=[_citation(a) for a in cited])


@router.post("/reindex", response_model=ReindexOut)
def reindex(request: Request, _: PlatformAdmin) -> ReindexOut:
    """重建全部已发布 API 的向量索引，用于更换向量化模型之后。"""
    llm = _llm(request)
    if not llm.is_configured("embedding"):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "向量化模型未配置")
    indexer: ApiIndexer = request.app.state.indexer
    try:
        return ReindexOut(indexed=indexer.rebuild())
    except (LlmError, LlmNotConfigured) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"重建索引失败：{e}") from e
