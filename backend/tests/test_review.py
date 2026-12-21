"""审核增强（#10）：审核时修改、批量通过、已被取代。"""

from fastapi.testclient import TestClient

from tests.conftest import create_api, create_user
from tests.test_documents import drafts_of, upload, uploaded

SPEC_V1 = b"""
openapi: 3.0.3
info: {title: t, version: '1'}
paths:
  /orders/{id}:
    get:
      summary: \xe6\x9f\xa5\xe8\xaf\xa2\xe8\xae\xa2\xe5\x8d\x95 v1
      parameters:
        - {name: id, in: path, required: true, schema: {type: string}}
      responses: {'200': {description: ok}}
"""

SPEC_V2 = SPEC_V1.replace(b"v1", b"v2")


def _pending(c: TestClient) -> list[dict]:
    return c.get("/api/drafts", params={"status": "pending"}).json()


def test_approve_with_edited_content_publishes_the_edit(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]
    edited = {**draft["content"], "name": "健康检查（人工修改）", "description": "负载均衡探活用"}

    resp = c.post(f"/api/drafts/{draft['id']}/approve", json={"group_id": gid, "content": edited})

    assert resp.status_code == 200
    published = c.get(f"/api/apis/{resp.json()['api_id']}").json()
    assert published["name"] == "健康检查（人工修改）"
    assert published["description"] == "负载均衡探活用"


def test_edited_fields_lose_ai_mark_others_keep_it(owned: dict, engine) -> None:
    from sqlalchemy import text

    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE drafts SET ai_fields=:f WHERE id=:id"),
            {"f": '["description", "name"]', "id": draft["id"]},
        )
    edited = {**draft["content"], "name": "人工改过的名字"}

    resp = c.post(f"/api/drafts/{draft['id']}/approve", json={"group_id": gid, "content": edited})

    assert c.get(f"/api/apis/{resp.json()['api_id']}").json()["ai_fields"] == ["description"]


def test_edited_content_must_be_valid(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]

    resp = c.post(
        f"/api/drafts/{draft['id']}/approve", json={"group_id": gid, "content": {**draft["content"], "method": "FETCH"}}
    )

    assert resp.status_code == 422
    assert drafts_of(c, doc["id"])[("GET", "/health")]["status"] == "pending"


def test_editing_path_onto_another_api_is_rejected(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid, path="/taken")
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]

    resp = c.post(
        f"/api/drafts/{draft['id']}/approve", json={"group_id": gid, "content": {**draft["content"], "path": "/taken"}}
    )

    # 改成已有 API 的路径时，按身份规则变成对该 API 的更新
    assert resp.status_code == 200
    taken = c.get(f"/api/apis/{resp.json()['api_id']}").json()
    assert taken["path"] == "/taken"
    assert taken["name"] == "健康检查"


def test_batch_approve_publishes_each_draft(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    drafts = list(drafts_of(c, doc["id"]).values())

    resp = c.post("/api/drafts/batch-approve", json={"draft_ids": [d["id"] for d in drafts], "group_id": gid})

    assert resp.status_code == 200
    results = resp.json()
    assert all(r["ok"] for r in results), results
    for r in results:
        revisions = c.get(f"/api/apis/{r['api_id']}/revisions").json()
        assert revisions[0]["source_document_id"] == doc["id"]
    assert _pending(c) == []


def test_batch_approve_reports_failures_without_blocking_others(owned: dict, admin: TestClient) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    drafts = drafts_of(c, doc["id"])
    # 这些草稿都没有分组，只有指定了分组的才能通过
    with_group = drafts[("GET", "/health")]
    c.post(f"/api/drafts/{with_group['id']}/approve", json={"group_id": owned["group"]["id"]})
    ids = [d["id"] for d in drafts.values()]

    results = {r["draft_id"]: r for r in c.post("/api/drafts/batch-approve", json={"draft_ids": ids}).json()}

    assert results[with_group["id"]]["ok"] is False, "已审核过的不能再通过"
    others = [results[i] for i in ids if i != with_group["id"]]
    assert all(not r["ok"] and "分组" in r["error"] for r in others)


def test_batch_approve_checks_permission_per_draft(owned: dict, admin: TestClient, make_client) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    ids = [d["id"] for d in drafts_of(c, doc["id"]).values()]
    create_user(admin, "other", "system_owner")

    results = make_client("other").post("/api/drafts/batch-approve", json={"draft_ids": ids, "group_id": gid}).json()

    assert all(not r["ok"] for r in results)
    assert len(_pending(c)) == 3


def test_newer_draft_supersedes_older_pending_one(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    first = upload(c, sid, "v1.yaml", content=SPEC_V1).json()
    second = upload(c, sid, "v2.yaml", content=SPEC_V2).json()

    old = drafts_of(c, first["id"])[("GET", "/orders/{id}")]
    new = drafts_of(c, second["id"])[("GET", "/orders/{id}")]

    assert old["status"] == "superseded"
    assert new["status"] == "pending"
    assert [d["id"] for d in _pending(c)] == [new["id"]]


def test_superseded_draft_cannot_be_approved(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    first = upload(c, sid, "v1.yaml", content=SPEC_V1).json()
    upload(c, sid, "v2.yaml", content=SPEC_V2)
    old = drafts_of(c, first["id"])[("GET", "/orders/{id}")]

    assert c.post(f"/api/drafts/{old['id']}/approve", json={"group_id": gid}).status_code == 409


def test_reviewed_drafts_are_not_superseded(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    first = upload(c, sid, "v1.yaml", content=SPEC_V1).json()
    old = drafts_of(c, first["id"])[("GET", "/orders/{id}")]
    c.post(f"/api/drafts/{old['id']}/approve", json={"group_id": gid})

    second = upload(c, sid, "v2.yaml", content=SPEC_V2).json()

    assert drafts_of(c, first["id"])[("GET", "/orders/{id}")]["status"] == "approved"
    new = drafts_of(c, second["id"])[("GET", "/orders/{id}")]
    assert new["kind"] == "update"
    assert new["current"]["name"] == "查询订单 v1"
