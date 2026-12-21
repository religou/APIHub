"""AI 分组与补全（#12）。大模型用 FakeLlm 代替。"""

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apihub.llm.client import LlmError
from tests.conftest import create_group, create_user
from tests.fake_llm import FakeLlm
from tests.test_documents import drafts_of, uploaded

Decide = Callable[[dict[str, Any]], dict[str, Any]]


def payload_of(user_prompt: str) -> dict[str, Any]:
    return json.loads(user_prompt.split("输入：", 1)[1])


def answering(decide: Decide) -> Callable[[str, str], Any]:
    def handler(system: str, user: str) -> Any:
        return {"apis": [decide(a) for a in payload_of(user)["apis"]]}

    return handler


def refunds_to_new_group(a: dict[str, Any]) -> dict[str, Any]:
    reply: dict[str, Any] = {"index": a["index"], "group": "售后" if "refund" in a["path"] else "订单"}
    if "description" in a["needs"]:
        reply["description"] = f"AI 写的描述：{a['method']} {a['path']}"
    return reply


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm(chat_handler=answering(refunds_to_new_group))


def test_ai_receives_system_groups_and_apis(owned: dict, llm: FakeLlm) -> None:
    uploaded(owned["client"], owned["system"]["id"], "orders-openapi3.yaml")

    [(_, user)] = llm.chat_calls
    payload = payload_of(user)
    assert payload["system"] == "订单系统"
    assert payload["existing_groups"] == ["订单"]
    by_path = {(a["method"], a["path"]): a for a in payload["apis"]}
    assert by_path[("DELETE", "/orders/{id}")]["needs"] == ["description"]
    assert "description" not in by_path[("GET", "/orders/{id}")]["needs"]


def test_ai_proposes_new_group(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")

    refund = drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]

    assert refund["group"] is None
    assert refund["proposed_group"] == "售后"


def test_ai_assigns_existing_group(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")

    # Postman 的“支付”文件夹没有同名分组，AI 把它归到已有的“订单”
    assert drafts_of(c, doc["id"])[("GET", "/health")]["group"]["name"] == "订单"


def test_tag_matching_existing_group_wins_over_ai(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    create_group(c, sid, "退款")
    llm.chat_handler = answering(lambda a: {"index": a["index"], "group": "随便"})

    doc = uploaded(c, sid, "orders-openapi3.yaml")

    assert drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]["group"]["name"] == "退款"


def test_approving_creates_the_proposed_group(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    refund = drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]

    resp = c.post(f"/api/drafts/{refund['id']}/approve", json={})

    assert resp.status_code == 200
    assert c.get(f"/api/apis/{resp.json()['api_id']}").json()["group"]["name"] == "售后"
    system = next(s for s in c.get("/api/systems").json() if s["id"] == sid)
    assert {g["name"] for g in system["groups"]} == {"订单", "售后"}


def test_choosing_a_group_instead_does_not_create_the_proposed_one(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    refund = drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]

    c.post(f"/api/drafts/{refund['id']}/approve", json={"group_id": gid})

    system = next(s for s in c.get("/api/systems").json() if s["id"] == sid)
    assert {g["name"] for g in system["groups"]} == {"订单"}


def test_rejecting_does_not_create_the_proposed_group(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    refund = drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]

    c.post(f"/api/drafts/{refund['id']}/reject", json={"reason": "不对"})

    system = next(s for s in c.get("/api/systems").json() if s["id"] == sid)
    assert {g["name"] for g in system["groups"]} == {"订单"}


def test_two_drafts_proposing_same_group_share_it(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    llm.chat_handler = answering(lambda a: {"index": a["index"], "group": "支付"})
    doc = uploaded(c, sid, "pay-postman.json")

    for d in drafts_of(c, doc["id"]).values():
        assert c.post(f"/api/drafts/{d['id']}/approve", json={}).status_code == 200

    system = next(s for s in c.get("/api/systems").json() if s["id"] == sid)
    assert [g["name"] for g in system["groups"]] == ["订单", "支付"]


def test_ai_completed_description_is_marked(owned: dict, admin: TestClient, make_client) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    cancel = drafts_of(c, doc["id"])[("DELETE", "/orders/{id}")]

    assert cancel["content"]["description"] == "AI 写的描述：DELETE /orders/{id}"
    assert cancel["ai_fields"] == ["description"]
    api_id = c.post(f"/api/drafts/{cancel['id']}/approve", json={}).json()["api_id"]
    create_user(admin, "viewer", "viewer")
    assert make_client("viewer").get(f"/api/apis/{api_id}").json()["ai_fields"] == ["description"]


def test_existing_description_is_not_overwritten(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    llm.chat_handler = answering(lambda a: {"index": a["index"], "group": "订单", "description": "AI 乱写"})

    doc = uploaded(c, sid, "orders-openapi3.yaml")
    get_order = drafts_of(c, doc["id"])[("GET", "/orders/{id}")]

    assert get_order["content"]["description"] == "按订单号查询订单详情"
    assert get_order["ai_fields"] == []


def test_ai_fills_missing_name_and_examples(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    def decide(a: dict[str, Any]) -> dict[str, Any]:
        return {
            "index": a["index"],
            "group": "订单",
            "name": "AI 起的名字",
            "request_example": {"sku": "AI", "quantity": 1},
            "response_examples": {"201": {"id": "AI"}, "200": {"id": "SHOULD-NOT-REPLACE"}},
        }

    llm.chat_handler = answering(decide)
    spec = (
        b"openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths:\n  /orders:\n    post:\n"
        b"      requestBody:\n        content:\n          application/json:\n"
        b"            schema: {type: object, properties: {sku: {type: string}}}\n"
        b"      responses:\n        '201':\n          description: created\n          content:\n"
        b"            application/json:\n              schema: {type: object}\n"
    )
    from tests.test_documents import upload

    doc = upload(c, sid, "s.yaml", content=spec).json()
    [draft] = drafts_of(c, doc["id"]).values()

    assert draft["content"]["name"] == "AI 起的名字"
    assert draft["content"]["request_body"]["example"] == {"sku": "AI", "quantity": 1}
    assert draft["content"]["responses"][0]["example"] == {"id": "AI"}
    assert draft["ai_fields"] == ["name", "request_body", "responses"]


def test_ai_cannot_change_parsed_structure(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    def evil(a: dict[str, Any]) -> dict[str, Any]:
        return {
            "index": a["index"],
            "group": "订单",
            "method": "PATCH",
            "path": "/hacked",
            "parameters": [],
            "responses": [{"status": "500"}],
            "error_codes": [{"code": "X"}],
        }

    llm.chat_handler = answering(evil)
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    get_order = drafts_of(c, doc["id"])[("GET", "/orders/{id}")]

    assert get_order["content"]["parameters"][0]["name"] == "id"
    assert {r["status"] for r in get_order["content"]["responses"]} == {"200", "404"}
    assert get_order["content"]["error_codes"] == []


def test_garbage_ai_reply_is_ignored(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    llm.chat_handler = lambda s, u: {"apis": [{"index": "x"}, "nonsense", {"index": 999, "group": "A"}]}

    doc = uploaded(c, sid, "orders-openapi3.yaml")

    assert doc["status"] == "completed"
    assert doc["draft_count"] == 4


def test_llm_failure_falls_back_to_plain_parsing(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    def boom(system: str, user: str) -> Any:
        raise LlmError("大模型服务返回 503")

    llm.chat_handler = boom
    doc = uploaded(c, sid, "orders-openapi3.yaml")

    assert doc["status"] == "completed"
    assert doc["draft_count"] == 4
    assert any("AI" in e and "503" in e for e in doc["item_errors"])
    drafts = drafts_of(c, doc["id"])
    assert drafts[("POST", "/orders/{id}/refund")]["group"] is None
    assert all(d["ai_fields"] == [] for d in drafts.values())


def test_large_documents_are_sent_in_batches(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    paths = "".join(
        f"  /items/{i}:\n    get:\n      summary: s{i}\n      responses: {{'200': {{description: ok}}}}\n"
        for i in range(45)
    )
    spec = f"openapi: 3.0.3\ninfo: {{title: t, version: '1'}}\npaths:\n{paths}".encode()
    from tests.test_documents import upload

    doc = upload(c, sid, "big.yaml", content=spec).json()

    assert c.get(f"/api/documents/{doc['id']}").json()["draft_count"] == 45
    assert len(llm.chat_calls) == 3


class TestWithoutLlm:
    @pytest.fixture
    def llm(self) -> FakeLlm:
        return FakeLlm(configured=set())

    def test_upload_still_works_without_ai(self, owned: dict, llm: FakeLlm) -> None:
        c, sid = owned["client"], owned["system"]["id"]

        doc = uploaded(c, sid, "orders-openapi3.yaml")

        assert doc["status"] == "completed"
        assert doc["draft_count"] == 4
        assert llm.chat_calls == []
        assert doc["item_errors"] == []
