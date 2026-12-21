"""不指定系统上传与未归属区（#14）。大模型用 FakeLlm 代替。"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import create_api, create_group, create_system, create_user
from tests.fake_llm import FakeLlm
from tests.test_documents import drafts_of, upload

ROUTES = {"/payments": "支付系统", "/payments/{paymentId}": "支付系统", "/health": "不存在的系统"}


def handler(system: str, user: str) -> Any:
    payload = json.loads(user.split("输入：", 1)[1])
    if "归属" in system:
        return {"apis": [{"index": a["index"], "system": ROUTES.get(a["path"])} for a in payload["apis"]]}
    return {"apis": [{"index": a["index"]} for a in payload["apis"]]}


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm(chat_handler=handler)


@pytest.fixture
def systems(admin: TestClient) -> dict:
    pay = create_system(admin, "支付系统")
    pay_group = create_group(admin, pay["id"], "支付")
    orders = create_system(admin, "订单系统")
    return {"pay": pay, "pay_group": pay_group, "orders": orders}


def _upload_unassigned(c: TestClient, fixture: str = "pay-postman.json") -> dict:
    resp = upload(c, None, fixture)
    assert resp.status_code == 202, resp.text
    return c.get(f"/api/documents/{resp.json()['id']}").json()


def test_admin_uploads_without_system(admin: TestClient, systems: dict) -> None:
    doc = _upload_unassigned(admin)

    assert doc["status"] == "completed"
    assert doc["system"] is None
    drafts = drafts_of(admin, doc["id"])
    assert drafts[("POST", "/payments")]["system"]["name"] == "支付系统"
    assert drafts[("GET", "/payments/{paymentId}")]["system"]["name"] == "支付系统"
    assert drafts[("GET", "/health")]["system"] is None


def test_ai_is_told_the_existing_systems(admin: TestClient, systems: dict, llm: FakeLlm) -> None:
    _upload_unassigned(admin)

    user = next(u for s, u in llm.chat_calls if "归属" in s)
    payload = json.loads(user.split("输入：", 1)[1])
    assert set(payload["systems"]) == {"支付系统", "订单系统"}


def test_assigned_drafts_are_matched_and_grouped_in_their_system(admin: TestClient, systems: dict) -> None:
    existing = create_api(admin, systems["pay"]["id"], systems["pay_group"]["id"], method="POST", path="/payments")

    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("POST", "/payments")]

    assert draft["kind"] == "update"
    assert draft["api_id"] == existing["id"]
    assert draft["group"]["name"] == "支付"


def test_one_document_can_feed_several_systems(admin: TestClient, systems: dict, llm: FakeLlm) -> None:
    def split(system: str, user: str) -> Any:
        payload = json.loads(user.split("输入：", 1)[1])
        if "归属" in system:
            return {
                "apis": [
                    {"index": a["index"], "system": "订单系统" if a["path"] == "/health" else "支付系统"}
                    for a in payload["apis"]
                ]
            }
        return {"apis": []}

    llm.chat_handler = split
    doc = _upload_unassigned(admin)

    by_system: dict[str, set] = {}
    for d in drafts_of(admin, doc["id"]).values():
        by_system.setdefault(d["system"]["name"], set()).add(d["path"])
    assert by_system == {"支付系统": {"/payments", "/payments/{paymentId}"}, "订单系统": {"/health"}}


def test_unassigned_drafts_are_listed_for_admin(admin: TestClient, systems: dict) -> None:
    _upload_unassigned(admin)

    unassigned = admin.get("/api/drafts", params={"unassigned": True}).json()

    assert [(d["method"], d["path"]) for d in unassigned] == [("GET", "/health")]
    assert unassigned[0]["can_review"] is False


def test_assigning_a_system_moves_draft_into_review_queue(admin: TestClient, systems: dict, make_client) -> None:
    owner = create_user(admin, "owner", "system_owner")
    admin.patch(f"/api/systems/{systems['orders']['id']}", json={"owner_ids": [owner["id"]]})
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("GET", "/health")]

    resp = admin.post(f"/api/drafts/{draft['id']}/assign", json={"system_id": systems["orders"]["id"]})

    assert resp.status_code == 200
    assert resp.json()["system"]["name"] == "订单系统"
    assert resp.json()["kind"] == "new"
    queue = make_client("owner").get("/api/drafts", params={"status": "pending"}).json()
    assert [d["id"] for d in queue] == [draft["id"]]
    assert queue[0]["can_review"] is True
    assert admin.get("/api/drafts", params={"unassigned": True}).json() == []


def test_assigning_rematches_identity(admin: TestClient, systems: dict) -> None:
    orders_id = systems["orders"]["id"]
    group = create_group(admin, orders_id, "运维")
    existing = create_api(admin, orders_id, group["id"], path="/health", name="健康检查（旧）")
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("GET", "/health")]

    assigned = admin.post(f"/api/drafts/{draft['id']}/assign", json={"system_id": orders_id}).json()

    assert assigned["kind"] == "update"
    assert assigned["api_id"] == existing["id"]
    assert assigned["current"]["name"] == "健康检查（旧）"


def test_assigning_supersedes_older_pending_draft(admin: TestClient, systems: dict) -> None:
    orders_id = systems["orders"]["id"]
    older = upload(admin, orders_id, "pay-postman.json").json()
    older_health = drafts_of(admin, older["id"])[("GET", "/health")]
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("GET", "/health")]

    admin.post(f"/api/drafts/{draft['id']}/assign", json={"system_id": orders_id})

    assert drafts_of(admin, older["id"])[("GET", "/health")]["status"] == "superseded"
    assert older_health["status"] == "pending"


def test_unassigned_draft_cannot_be_approved(admin: TestClient, systems: dict) -> None:
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("GET", "/health")]

    assert admin.post(f"/api/drafts/{draft['id']}/approve", json={}).status_code in (403, 422)


def test_only_admin_can_assign(admin: TestClient, systems: dict, make_client) -> None:
    owner = create_user(admin, "owner", "system_owner")
    admin.patch(f"/api/systems/{systems['orders']['id']}", json={"owner_ids": [owner["id"]]})
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("GET", "/health")]
    c = make_client("owner")

    assert c.post(f"/api/drafts/{draft['id']}/assign", json={"system_id": systems["orders"]["id"]}).status_code == 403
    assert c.get("/api/drafts", params={"unassigned": True}).json() == []


def test_assigned_draft_cannot_be_reassigned(admin: TestClient, systems: dict) -> None:
    doc = _upload_unassigned(admin)
    draft = drafts_of(admin, doc["id"])[("POST", "/payments")]

    resp = admin.post(f"/api/drafts/{draft['id']}/assign", json={"system_id": systems["orders"]["id"]})

    assert resp.status_code == 409


def test_system_owner_must_choose_a_system(admin: TestClient, systems: dict, make_client) -> None:
    create_user(admin, "owner", "system_owner")

    assert upload(make_client("owner"), None, "pay-postman.json").status_code == 422


def test_reprocessing_unassigned_document_does_not_duplicate(admin: TestClient, systems: dict) -> None:
    doc = _upload_unassigned(admin)

    admin.post(f"/api/documents/{doc['id']}/reprocess")

    assert admin.get(f"/api/documents/{doc['id']}").json()["draft_count"] == 3


def test_ai_failure_leaves_everything_unassigned(admin: TestClient, systems: dict, llm: FakeLlm) -> None:
    from apihub.llm.client import LlmError

    def boom(system: str, user: str) -> Any:
        raise LlmError("超时")

    llm.chat_handler = boom
    doc = _upload_unassigned(admin)

    assert doc["status"] == "completed"
    assert all(d["system"] is None for d in drafts_of(admin, doc["id"]).values())
    assert any("超时" in e for e in doc["item_errors"])


class TestWithoutLlm:
    @pytest.fixture
    def llm(self) -> FakeLlm:
        return FakeLlm(configured=set())

    def test_everything_goes_to_unassigned(self, admin: TestClient, systems: dict) -> None:
        doc = _upload_unassigned(admin)

        assert doc["status"] == "completed"
        assert len(admin.get("/api/drafts", params={"unassigned": True}).json()) == 3
