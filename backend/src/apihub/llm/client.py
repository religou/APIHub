"""大模型接入层。

所有 AI 功能只通过 Llm 接口调用大模型；测试时换成假实现。
真实实现兼容 OpenAI 接口格式，对话模型和向量化模型分开配置，配置每次调用时从数据库读取。
"""

import json
from typing import Any, Literal, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from apihub.llm.crypto import SecretBox
from apihub.models import LlmConfig

LlmKind = Literal["chat", "embedding"]
TIMEOUT = httpx.Timeout(120.0, connect=10.0)


class LlmNotConfigured(Exception):
    """对应的大模型还没有配置。"""


class LlmError(Exception):
    """调用大模型失败。"""


class Llm(Protocol):
    def is_configured(self, kind: LlmKind) -> bool: ...

    def chat_json(self, system: str, user: str) -> Any:
        """发送一轮对话，要求模型返回 JSON，返回解析后的对象。"""
        ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class Endpoint:
    """一个兼容 OpenAI 接口的服务地址。"""

    def __init__(self, base_url: str, model: str, api_key: str, transport: httpx.BaseTransport | None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.transport = transport

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            with httpx.Client(transport=self.transport, timeout=TIMEOUT) as client:
                resp = client.post(f"{self.base_url}{path}", json=body, headers=headers)
        except httpx.HTTPError as e:
            raise LlmError(f"无法连接大模型服务：{e}") from e
        if resp.status_code >= 400:
            raise LlmError(f"大模型服务返回 {resp.status_code}：{resp.text[:300]}")
        try:
            return resp.json()
        except ValueError as e:
            raise LlmError("大模型服务返回的不是 JSON") from e

    def chat_json(self, system: str, user: str) -> Any:
        data = self._post(
            "/chat/completions",
            {
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LlmError("大模型返回的结构不符合 OpenAI 格式") from e
        return parse_json_reply(content)

    def embed(self, texts: list[str]) -> list[list[float]]:
        data = self._post("/embeddings", {"model": self.model, "input": texts})
        try:
            vectors = [item["embedding"] for item in data["data"]]
        except (KeyError, TypeError) as e:
            raise LlmError("向量化模型返回的结构不符合 OpenAI 格式") from e
        if len(vectors) != len(texts):
            raise LlmError("向量化模型返回的向量数量不对")
        return vectors


def parse_json_reply(content: Any) -> Any:
    """解析模型回复中的 JSON，容忍外面包了 ```json 代码块。"""
    if not isinstance(content, str):
        raise LlmError("大模型回复为空")
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LlmError(f"大模型回复不是合法的 JSON：{content[:200]}") from e


class ConfiguredLlm:
    """从数据库读取配置的真实实现。"""

    def __init__(
        self, factory: sessionmaker[Session], box: SecretBox, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.factory = factory
        self.box = box
        self.transport = transport

    def _config(self, kind: LlmKind) -> LlmConfig | None:
        with self.factory() as db:
            return db.execute(select(LlmConfig).where(LlmConfig.kind == kind)).scalar_one_or_none()

    def endpoint(self, kind: LlmKind) -> Endpoint:
        cfg = self._config(kind)
        if cfg is None:
            raise LlmNotConfigured(kind)
        key = self.box.decrypt(cfg.api_key_encrypted) if cfg.api_key_encrypted else ""
        return Endpoint(cfg.base_url, cfg.model, key, self.transport)

    def is_configured(self, kind: LlmKind) -> bool:
        return self._config(kind) is not None

    def chat_json(self, system: str, user: str) -> Any:
        return self.endpoint("chat").chat_json(system, user)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.endpoint("embedding").embed(texts)
