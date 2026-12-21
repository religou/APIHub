"""大模型配置与接入层（#11）。

对外部大模型服务的 HTTP 调用用 httpx.MockTransport 模拟。
"""

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apihub.app import create_app
from apihub.config import Settings
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, create_user, login


class FakeProvider:
    """模拟兼容 OpenAI 接口的服务，记录收到的请求。"""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.fail_with: int | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_with:
            return httpx.Response(self.fail_with, json={"error": {"message": "invalid api key"}})
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})
        if request.url.path.endswith("/embeddings"):
            body = json.loads(request.content)
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]} for _ in body["input"]]})
        return httpx.Response(404)


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def llm_admin(settings: Settings, provider: FakeProvider) -> Iterator[TestClient]:
    app = create_app(settings, llm_transport=httpx.MockTransport(provider.handler))
    with TestClient(app) as c:
        login(c, ADMIN_USERNAME, ADMIN_PASSWORD)
        yield c


CHAT = {"base_url": "https://llm.example.com/v1", "model": "qwen-max", "api_key": "sk-secret-123"}
EMBED = {"base_url": "https://emb.example.com/v1", "model": "bge-m3", "api_key": "sk-embed-456"}


def _configs(c: TestClient) -> dict[str, dict]:
    return {cfg["kind"]: cfg for cfg in c.get("/api/llm-config").json()}


def test_nothing_is_configured_initially(llm_admin: TestClient) -> None:
    assert llm_admin.get("/api/llm-status").json() == {"chat": False, "embedding": False}


def test_admin_saves_chat_and_embedding_separately(llm_admin: TestClient) -> None:
    assert llm_admin.put("/api/llm-config/chat", json=CHAT).status_code == 200

    configs = _configs(llm_admin)
    assert configs["chat"]["base_url"] == "https://llm.example.com/v1"
    assert configs["chat"]["model"] == "qwen-max"
    assert configs["chat"]["has_api_key"] is True
    assert configs["embedding"]["has_api_key"] is False
    assert llm_admin.get("/api/llm-status").json() == {"chat": True, "embedding": False}

    llm_admin.put("/api/llm-config/embedding", json=EMBED)
    assert llm_admin.get("/api/llm-status").json() == {"chat": True, "embedding": True}


def test_api_key_is_never_returned(llm_admin: TestClient) -> None:
    llm_admin.put("/api/llm-config/chat", json=CHAT)

    raw = llm_admin.get("/api/llm-config").text

    assert "sk-secret-123" not in raw


def test_api_key_is_encrypted_at_rest(llm_admin: TestClient, engine) -> None:
    llm_admin.put("/api/llm-config/chat", json=CHAT)

    with engine.connect() as conn:
        stored = conn.execute(text("SELECT api_key_encrypted FROM llm_configs WHERE kind='chat'")).scalar_one()

    assert stored
    assert "sk-secret-123" not in stored


def test_saving_without_key_keeps_the_old_key(llm_admin: TestClient, provider: FakeProvider) -> None:
    llm_admin.put("/api/llm-config/chat", json=CHAT)

    llm_admin.put("/api/llm-config/chat", json={"base_url": CHAT["base_url"], "model": "qwen-plus"})
    llm_admin.post("/api/llm-config/chat/test", json={})

    assert _configs(llm_admin)["chat"]["model"] == "qwen-plus"
    assert provider.requests[-1].headers["authorization"] == "Bearer sk-secret-123"


def test_connectivity_test_for_chat(llm_admin: TestClient, provider: FakeProvider) -> None:
    resp = llm_admin.post("/api/llm-config/chat/test", json=CHAT)

    assert resp.json() == {"ok": True, "error": None}
    sent = provider.requests[-1]
    assert str(sent.url) == "https://llm.example.com/v1/chat/completions"
    assert json.loads(sent.content)["model"] == "qwen-max"


def test_connectivity_test_for_embedding(llm_admin: TestClient, provider: FakeProvider) -> None:
    resp = llm_admin.post("/api/llm-config/embedding/test", json=EMBED)

    assert resp.json()["ok"] is True
    assert str(provider.requests[-1].url) == "https://emb.example.com/v1/embeddings"


def test_connectivity_failure_shows_reason(llm_admin: TestClient, provider: FakeProvider) -> None:
    provider.fail_with = 401

    resp = llm_admin.post("/api/llm-config/chat/test", json=CHAT)

    assert resp.json()["ok"] is False
    assert "401" in resp.json()["error"]


def test_connectivity_test_does_not_save(llm_admin: TestClient) -> None:
    llm_admin.post("/api/llm-config/chat/test", json=CHAT)

    assert llm_admin.get("/api/llm-status").json()["chat"] is False


def test_invalid_base_url_is_rejected(llm_admin: TestClient) -> None:
    resp = llm_admin.put("/api/llm-config/chat", json={**CHAT, "base_url": "not a url"})

    assert resp.status_code == 422


def test_unknown_kind_is_404_or_422(llm_admin: TestClient) -> None:
    assert llm_admin.put("/api/llm-config/vision", json=CHAT).status_code in (404, 422)


def test_only_admin_can_see_or_change_config(llm_admin: TestClient, make_client) -> None:
    create_user(llm_admin, "owner", "system_owner")
    c = make_client("owner")

    assert c.get("/api/llm-config").status_code == 403
    assert c.put("/api/llm-config/chat", json=CHAT).status_code == 403
    assert c.post("/api/llm-config/chat/test", json=CHAT).status_code == 403
    assert c.get("/api/llm-status").status_code == 200


def test_configured_client_sends_json_chat_and_parses_reply(
    llm_admin: TestClient, provider: FakeProvider, settings: Settings
) -> None:
    llm_admin.put("/api/llm-config/chat", json=CHAT)
    llm = llm_admin.app.state.llm

    reply = llm.chat_json("你是助手", "回答 ok")

    assert reply == {"ok": True}
    body = json.loads(provider.requests[-1].content)
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": "你是助手"}


def test_configured_client_embeds(llm_admin: TestClient) -> None:
    llm_admin.put("/api/llm-config/embedding", json=EMBED)

    assert llm_admin.app.state.llm.embed(["a", "b"]) == [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]]


def test_unconfigured_client_raises(llm_admin: TestClient) -> None:
    from apihub.llm.client import LlmNotConfigured

    with pytest.raises(LlmNotConfigured):
        llm_admin.app.state.llm.chat_json("s", "u")


def test_fake_llm_can_be_injected(settings: Settings) -> None:
    from tests.fake_llm import FakeLlm

    fake = FakeLlm(chat_replies=[{"hello": "world"}])
    with TestClient(create_app(settings, llm=fake)) as c:
        assert c.app.state.llm.chat_json("s", "u") == {"hello": "world"}
        login(c, ADMIN_USERNAME, ADMIN_PASSWORD)
        assert c.get("/api/llm-status").json() == {"chat": True, "embedding": True}
