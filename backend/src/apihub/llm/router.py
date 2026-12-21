from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select

from apihub.auth.current_user import CurrentUser, PlatformAdmin
from apihub.deps import DbSession
from apihub.llm.client import Endpoint, Llm, LlmError, LlmKind
from apihub.llm.crypto import SecretBox
from apihub.models import LlmConfig

router = APIRouter(tags=["llm"])

KINDS: tuple[LlmKind, ...] = ("chat", "embedding")


class ConfigOut(BaseModel):
    kind: LlmKind
    base_url: str
    model: str
    has_api_key: bool
    updated_at: datetime | None


class ConfigIn(BaseModel):
    base_url: HttpUrl
    model: Annotated[str, Field(min_length=1, max_length=200)]
    # 不传表示保留原来的密钥；传空字符串表示清除
    api_key: str | None = None


class TestIn(BaseModel):
    base_url: HttpUrl | None = None
    model: str | None = None
    api_key: str | None = None


class TestOut(BaseModel):
    ok: bool
    error: str | None


class StatusOut(BaseModel):
    chat: bool
    embedding: bool


def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


def _get(db: DbSession, kind: LlmKind) -> LlmConfig | None:
    return db.execute(select(LlmConfig).where(LlmConfig.kind == kind)).scalar_one_or_none()


@router.get("/llm-status", response_model=StatusOut)
def llm_status(request: Request, _: CurrentUser) -> StatusOut:
    """各类模型是否已配置，供前端决定是否显示 AI 功能。"""
    llm: Llm = request.app.state.llm
    return StatusOut(chat=llm.is_configured("chat"), embedding=llm.is_configured("embedding"))


@router.get("/llm-config", response_model=list[ConfigOut])
def list_config(db: DbSession, _: PlatformAdmin) -> list[ConfigOut]:
    out = []
    for kind in KINDS:
        cfg = _get(db, kind)
        out.append(
            ConfigOut(
                kind=kind,
                base_url=cfg.base_url if cfg else "",
                model=cfg.model if cfg else "",
                has_api_key=bool(cfg and cfg.api_key_encrypted),
                updated_at=cfg.updated_at if cfg else None,
            )
        )
    return out


@router.put("/llm-config/{kind}", response_model=ConfigOut)
def save_config(kind: LlmKind, body: ConfigIn, request: Request, db: DbSession, user: PlatformAdmin) -> ConfigOut:
    cfg = _get(db, kind)
    if cfg is None:
        cfg = LlmConfig(kind=kind)
        db.add(cfg)
    cfg.base_url = str(body.base_url).rstrip("/")
    cfg.model = body.model
    if body.api_key is not None:
        cfg.api_key_encrypted = _box(request).encrypt(body.api_key) if body.api_key else None
    cfg.updated_by_id = user.id
    db.commit()
    db.refresh(cfg)
    return ConfigOut(
        kind=kind,
        base_url=cfg.base_url,
        model=cfg.model,
        has_api_key=bool(cfg.api_key_encrypted),
        updated_at=cfg.updated_at,
    )


@router.post("/llm-config/{kind}/test", response_model=TestOut)
def test_config(kind: LlmKind, body: TestIn, request: Request, db: DbSession, _: PlatformAdmin) -> TestOut:
    """用表单里的值（没填的用已保存的值）测试连通性，不保存。"""
    saved = _get(db, kind)
    base_url = str(body.base_url) if body.base_url else (saved.base_url if saved else "")
    model = body.model or (saved.model if saved else "")
    if body.api_key is not None:
        key = body.api_key
    elif saved and saved.api_key_encrypted:
        key = _box(request).decrypt(saved.api_key_encrypted)
    else:
        key = ""
    if not base_url or not model:
        return TestOut(ok=False, error="请先填写接口地址和模型名")
    endpoint = Endpoint(base_url, model, key, request.app.state.llm_transport)
    try:
        if kind == "chat":
            endpoint.chat_json("你是连通性测试助手。", '只回复 JSON：{"ok": true}')
        else:
            endpoint.embed(["连通性测试"])
    except LlmError as e:
        return TestOut(ok=False, error=str(e))
    return TestOut(ok=True, error=None)
