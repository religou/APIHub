"""完整文档与废弃提示（#15）。"""

from fastapi.testclient import TestClient

from tests.conftest import create_api, create_system, create_user
from tests.test_documents import FIXTURES

SPEC = b"""
openapi: 3.0.3
info: {title: t, version: '1'}
paths:
  /orders/{id}:
    get:
      summary: q
      responses: {'200': {description: ok}}
"""


def upload_complete(c: TestClient, system_id: int, content: bytes = SPEC, complete: bool = True) -> dict:
    resp = c.post(
        "/api/documents",
        data={"system_id": str(system_id), "is_complete": str(complete).lower()},
        files={"file": ("spec.yaml", content)},
    )
    assert resp.status_code == 202, resp.text
    return c.get(f"/api/documents/{resp.json()['id']}").json()


def hints(c: TestClient, **params: object) -> list[dict]:
    resp = c.get("/api/deprecation-hints", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _seed(owned: dict) -> dict:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    kept = create_api(c, sid, gid, path="/orders/{id}")
    gone = create_api(c, sid, gid, method="DELETE", path="/orders/{id}", name="取消订单")
    return {"kept": kept, "gone": gone}


def test_complete_document_missing_an_api_creates_hint(owned: dict) -> None:
    apis = _seed(owned)
    c = owned["client"]

    doc = upload_complete(c, owned["system"]["id"])

    assert doc["is_complete"] is True
    [hint] = hints(c, status="pending")
    assert hint["api"]["id"] == apis["gone"]["id"]
    assert hint["api"]["method"] == "DELETE"
    assert hint["api"]["name"] == "取消订单"
    assert hint["document_id"] == doc["id"]
    assert hint["system"]["name"] == "订单系统"


def test_incomplete_document_creates_no_hint(owned: dict) -> None:
    _seed(owned)

    upload_complete(owned["client"], owned["system"]["id"], complete=False)

    assert hints(owned["client"]) == []


def test_no_hint_when_nothing_is_missing(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid, path="/orders/{id}")

    upload_complete(c, sid)

    assert hints(c) == []


def test_deprecated_apis_do_not_trigger_hints(owned: dict) -> None:
    apis = _seed(owned)
    c = owned["client"]
    c.post(f"/api/apis/{apis['gone']['id']}/deprecation", json={"deprecated": True})

    upload_complete(c, owned["system"]["id"])

    assert hints(c) == []


def test_other_systems_are_not_affected(owned: dict, admin: TestClient) -> None:
    _seed(owned)
    other = create_system(admin, "用户中心")
    from tests.conftest import create_group

    group = create_group(admin, other["id"], "通用")
    create_api(admin, other["id"], group["id"], path="/users")

    upload_complete(owned["client"], owned["system"]["id"])

    assert {h["api"]["path"] for h in hints(admin)} == {"/orders/{id}"}


def test_accepting_hint_deprecates_api(owned: dict) -> None:
    apis = _seed(owned)
    c = owned["client"]
    upload_complete(c, owned["system"]["id"])
    [hint] = hints(c, status="pending")

    resp = c.post(f"/api/deprecation-hints/{hint['id']}/accept")

    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"
    gone = c.get(f"/api/apis/{apis['gone']['id']}").json()
    assert gone["deprecated"] is True
    assert c.get(f"/api/apis/{apis['gone']['id']}/revisions").json()[0]["kind"] == "deprecated"
    assert hints(c, status="pending") == []


def test_dismissing_hint_keeps_api(owned: dict) -> None:
    apis = _seed(owned)
    c = owned["client"]
    upload_complete(c, owned["system"]["id"])
    [hint] = hints(c, status="pending")

    resp = c.post(f"/api/deprecation-hints/{hint['id']}/dismiss")

    assert resp.json()["status"] == "dismissed"
    assert c.get(f"/api/apis/{apis['gone']['id']}").json()["deprecated"] is False
    assert hints(c, status="pending") == []
    assert len(hints(c)) == 1


def test_handled_hint_cannot_be_handled_again(owned: dict) -> None:
    _seed(owned)
    c = owned["client"]
    upload_complete(c, owned["system"]["id"])
    [hint] = hints(c, status="pending")
    c.post(f"/api/deprecation-hints/{hint['id']}/dismiss")

    assert c.post(f"/api/deprecation-hints/{hint['id']}/accept").status_code == 409


def test_pending_hint_is_not_duplicated(owned: dict) -> None:
    _seed(owned)
    c = owned["client"]
    doc = upload_complete(c, owned["system"]["id"])

    c.post(f"/api/documents/{doc['id']}/reprocess")
    upload_complete(c, owned["system"]["id"])

    assert len(hints(c, status="pending")) == 1


def test_dismissed_hint_can_come_back_with_a_newer_document(owned: dict) -> None:
    _seed(owned)
    c = owned["client"]
    upload_complete(c, owned["system"]["id"])
    [hint] = hints(c, status="pending")
    c.post(f"/api/deprecation-hints/{hint['id']}/dismiss")

    upload_complete(c, owned["system"]["id"])

    assert len(hints(c, status="pending")) == 1


def test_failed_document_creates_no_hint(owned: dict) -> None:
    _seed(owned)

    doc = upload_complete(owned["client"], owned["system"]["id"], content=b"{broken")

    assert doc["status"] == "failed"
    assert hints(owned["client"]) == []


def test_complete_flag_requires_a_system(admin: TestClient) -> None:
    resp = admin.post(
        "/api/documents",
        data={"is_complete": "true"},
        files={"file": ("pay.json", (FIXTURES / "pay-postman.json").read_bytes())},
    )

    assert resp.status_code == 422


def test_only_managers_of_the_system_handle_hints(owned: dict, admin: TestClient, make_client) -> None:
    _seed(owned)
    upload_complete(owned["client"], owned["system"]["id"])
    [hint] = hints(owned["client"], status="pending")
    create_user(admin, "other", "system_owner")
    create_user(admin, "viewer", "viewer")
    other, viewer = make_client("other"), make_client("viewer")

    assert hints(other) == []
    assert other.post(f"/api/deprecation-hints/{hint['id']}/accept").status_code == 403
    assert viewer.get("/api/deprecation-hints").status_code == 403
    assert admin.post(f"/api/deprecation-hints/{hint['id']}/accept").status_code == 200
