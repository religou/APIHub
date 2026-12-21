"""上传结构化规范 → 生成草稿 → 审核 → 发布（#9，不经过 AI）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apihub.app import create_app
from apihub.config import Settings
from tests.conftest import create_api, create_group, create_system, create_user, login

FIXTURES = Path(__file__).parent / "fixtures"


def upload(c: TestClient, system_id: int | None, fixture: str, *, content: bytes | None = None):
    data = content if content is not None else (FIXTURES / fixture).read_bytes()
    form = {"system_id": str(system_id)} if system_id is not None else {}
    return c.post("/api/documents", data=form, files={"file": (fixture, data)})


def uploaded(c: TestClient, system_id: int, fixture: str) -> dict:
    resp = upload(c, system_id, fixture)
    assert resp.status_code == 202, resp.text
    return c.get(f"/api/documents/{resp.json()['id']}").json()


def drafts_of(c: TestClient, document_id: int) -> dict[tuple[str, str], dict]:
    drafts = c.get("/api/drafts", params={"document_id": document_id}).json()
    return {(d["method"], d["path"]): d for d in drafts}


def approve(c: TestClient, draft: dict, group_id: int | None = None):
    body = {"group_id": group_id} if group_id is not None else {}
    return c.post(f"/api/drafts/{draft['id']}/approve", json=body)


# ---------- 上传与解析 ----------


def test_upload_openapi3_creates_drafts(owned: dict) -> None:
    doc = uploaded(owned["client"], owned["system"]["id"], "orders-openapi3.yaml")

    assert doc["status"] == "completed"
    assert doc["draft_count"] == 4
    assert doc["filename"] == "orders-openapi3.yaml"
    drafts = drafts_of(owned["client"], doc["id"])
    assert set(drafts) == {
        ("GET", "/orders/{id}"),
        ("DELETE", "/orders/{id}"),
        ("POST", "/orders"),
        ("POST", "/orders/{id}/refund"),
    }
    assert all(d["kind"] == "new" and d["status"] == "pending" for d in drafts.values())


def test_openapi3_content_is_parsed_exactly(owned: dict) -> None:
    doc = uploaded(owned["client"], owned["system"]["id"], "orders-openapi3.yaml")
    drafts = drafts_of(owned["client"], doc["id"])

    get_order = drafts[("GET", "/orders/{id}")]["content"]
    assert get_order["name"] == "查询订单"
    assert get_order["description"] == "按订单号查询订单详情"
    assert get_order["parameters"] == [
        {"name": "id", "location": "path", "required": True, "type": "string", "description": "订单号"}
    ]
    ok = next(r for r in get_order["responses"] if r["status"] == "200")
    assert ok["example"] == {"id": "A001", "status": "PAID"}
    # $ref 被展开
    assert ok["schema"]["properties"]["items"]["items"]["properties"]["sku"] == {"type": "string"}

    create = drafts[("POST", "/orders")]["content"]
    assert create["name"] == "createOrder"
    assert create["parameters"][0]["location"] == "header"
    assert create["request_body"]["example"] == {"sku": "S1", "quantity": 2}
    assert create["request_body"]["schema"]["required"] == ["sku"]

    refund = drafts[("POST", "/orders/{id}/refund")]["content"]
    assert refund["error_codes"][0]["code"] == "REFUND_NOT_ALLOWED"


def test_swagger2_is_parsed(owned: dict) -> None:
    doc = uploaded(owned["client"], owned["system"]["id"], "users-swagger2.json")
    drafts = drafts_of(owned["client"], doc["id"])

    # basePath 拼进路径
    assert set(drafts) == {("GET", "/v1/users/{userId}"), ("PUT", "/v1/users/{userId}"), ("POST", "/v1/login")}
    get_user = drafts[("GET", "/v1/users/{userId}")]["content"]
    assert {p["name"]: p["type"] for p in get_user["parameters"]} == {"userId": "integer", "fields": "string"}
    assert get_user["responses"][0]["example"] == {"id": 1, "name": "张三"}
    put_user = drafts[("PUT", "/v1/users/{userId}")]["content"]
    assert put_user["request_body"]["description"] == "用户信息"
    # 自引用的 schema 不会无限展开
    assert put_user["request_body"]["schema"]["properties"]["name"] == {"type": "string"}
    login_ = drafts[("POST", "/v1/login")]["content"]
    assert login_["request_body"]["content_type"] == "application/x-www-form-urlencoded"
    assert set(login_["request_body"]["schema"]["properties"]) == {"username", "password"}


def test_postman_collection_is_parsed(owned: dict) -> None:
    doc = uploaded(owned["client"], owned["system"]["id"], "pay-postman.json")
    drafts = drafts_of(owned["client"], doc["id"])

    assert set(drafts) == {("POST", "/payments"), ("GET", "/payments/{paymentId}"), ("GET", "/health")}
    create = drafts[("POST", "/payments")]["content"]
    assert create["name"] == "创建支付单"
    assert create["description"] == "为订单创建支付单"
    params = {(p["location"], p["name"]): p for p in create["parameters"]}
    assert set(params) == {("query", "channel"), ("header", "X-Merchant-Id")}
    assert params[("header", "X-Merchant-Id")]["description"] == "商户号"
    assert create["request_body"]["example"] == {"orderId": "A001", "amount": 100}
    assert create["responses"][0]["status"] == "200"
    assert create["responses"][0]["example"] == {"paymentId": "P001"}
    get_one = drafts[("GET", "/payments/{paymentId}")]["content"]
    assert get_one["parameters"][0]["description"] == "支付单号"


def test_group_matched_by_tag_or_folder_name(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    refunds = create_group(c, sid, "退款")

    doc = uploaded(c, sid, "orders-openapi3.yaml")
    drafts = drafts_of(c, doc["id"])

    assert drafts[("POST", "/orders/{id}/refund")]["group"]["id"] == refunds["id"]
    assert drafts[("GET", "/orders/{id}")]["group"]["id"] == owned["group"]["id"]


def test_unknown_tag_leaves_group_empty(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")

    assert drafts_of(c, doc["id"])[("POST", "/orders/{id}/refund")]["group"] is None


def test_draft_matching_published_api_is_an_update(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    existing = create_api(c, sid, gid, path="/orders/{id}", name="旧名字")

    doc = uploaded(c, sid, "orders-openapi3.yaml")
    draft = drafts_of(c, doc["id"])[("GET", "/orders/{id}")]

    assert draft["kind"] == "update"
    assert draft["api_id"] == existing["id"]
    assert draft["current"]["name"] == "旧名字"


def test_invalid_file_fails_with_reason(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    resp = upload(c, sid, "broken.json", content=b"{not json")

    doc = c.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["error"]
    assert doc["draft_count"] == 0


def test_unrecognised_structure_fails(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    resp = upload(c, sid, "other.json", content=b'{"hello": "world"}')

    doc = c.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "failed"
    assert "OpenAPI" in doc["error"]


def test_unsupported_extension_is_rejected(owned: dict) -> None:
    resp = upload(owned["client"], owned["system"]["id"], "notes.exe", content=b"MZ")

    assert resp.status_code == 422


def test_reprocess_after_failure_keeps_existing_drafts(owned: dict, settings: Settings) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    first = drafts_of(c, doc["id"])

    resp = c.post(f"/api/documents/{doc['id']}/reprocess")

    assert resp.status_code == 202
    again = drafts_of(c, doc["id"])
    assert {k: d["id"] for k, d in again.items()} == {k: d["id"] for k, d in first.items()}
    assert c.get(f"/api/documents/{doc['id']}").json()["draft_count"] == 4


def test_original_file_can_be_downloaded(owned: dict, admin: TestClient, make_client) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    create_user(admin, "viewer", "viewer")

    resp = make_client("viewer").get(f"/api/documents/{doc['id']}/file")

    assert resp.status_code == 200
    assert resp.content == (FIXTURES / "pay-postman.json").read_bytes()


def test_document_list(owned: dict, admin: TestClient, make_client) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    uploaded(c, sid, "pay-postman.json")
    other = create_system(admin, "用户中心")
    uploaded(admin, other["id"], "users-swagger2.json")

    owner_docs = c.get("/api/documents").json()
    admin_docs = admin.get("/api/documents").json()

    assert [d["filename"] for d in owner_docs] == ["pay-postman.json"]
    assert {d["filename"] for d in admin_docs} == {"pay-postman.json", "users-swagger2.json"}
    assert owner_docs[0]["uploader"]["username"] == "owner"
    assert owner_docs[0]["system"]["name"] == "订单系统"


def test_processing_documents_fail_on_restart(owned: dict, settings: Settings, engine) -> None:
    from sqlalchemy import text

    doc = uploaded(owned["client"], owned["system"]["id"], "pay-postman.json")
    with engine.begin() as conn:
        conn.execute(text("UPDATE source_documents SET status='processing' WHERE id=:id"), {"id": doc["id"]})

    with TestClient(create_app(settings)) as restarted:
        login(restarted, "owner", "password-123")
        after = restarted.get(f"/api/documents/{doc['id']}").json()

    assert after["status"] == "failed"
    assert "重启" in after["error"]


# ---------- 权限 ----------


def test_owner_can_only_upload_to_own_system(owned: dict, admin: TestClient) -> None:
    other = create_system(admin, "用户中心")

    assert upload(owned["client"], other["id"], "pay-postman.json").status_code == 403


def test_viewer_cannot_upload_or_see_drafts(owned: dict, admin: TestClient, make_client) -> None:
    doc = uploaded(owned["client"], owned["system"]["id"], "pay-postman.json")
    create_user(admin, "viewer", "viewer")
    v = make_client("viewer")

    assert upload(v, owned["system"]["id"], "pay-postman.json").status_code == 403
    assert v.get("/api/drafts").status_code == 403
    assert v.get("/api/documents").status_code == 403
    draft = next(iter(drafts_of(owned["client"], doc["id"]).values()))
    assert v.get(f"/api/drafts/{draft['id']}").status_code == 403


def test_drafts_are_not_published(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    uploaded(c, sid, "pay-postman.json")

    assert c.get("/api/search", params={"q": "payments"}).json() == []


# ---------- 审核 ----------


def test_approve_new_draft_publishes_with_source_revision(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("POST", "/payments")]

    resp = approve(c, draft, gid)

    assert resp.status_code == 200
    api_id = resp.json()["api_id"]
    published = c.get(f"/api/apis/{api_id}").json()
    assert published["name"] == "创建支付单"
    assert published["group"]["id"] == gid
    [revision] = c.get(f"/api/apis/{api_id}/revisions").json()
    assert revision["source_document_id"] == doc["id"]
    assert revision["actor"]["username"] == "owner"
    assert drafts_of(c, doc["id"])[("POST", "/payments")]["status"] == "approved"


def test_approving_new_draft_requires_group(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("POST", "/payments")]

    assert approve(c, draft).status_code == 422


def test_group_from_other_system_is_rejected(owned: dict, admin: TestClient) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    foreign = create_group(admin, create_system(admin, "用户中心")["id"], "通用")

    assert approve(c, drafts_of(c, doc["id"])[("POST", "/payments")], foreign["id"]).status_code == 422


def test_approve_update_draft_overwrites_published_api(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    existing = create_api(c, sid, gid, path="/orders/{id}", name="旧名字")
    doc = uploaded(c, sid, "orders-openapi3.yaml")
    draft = drafts_of(c, doc["id"])[("GET", "/orders/{id}")]

    resp = approve(c, draft)

    assert resp.status_code == 200
    assert resp.json()["api_id"] == existing["id"]
    published = c.get(f"/api/apis/{existing['id']}").json()
    assert published["name"] == "查询订单"
    assert published["group"]["id"] == gid, "更新不改变分组"
    revisions = c.get(f"/api/apis/{existing['id']}/revisions").json()
    assert revisions[0]["source_document_id"] == doc["id"]
    assert len(revisions) == 2


def test_new_draft_becomes_update_if_api_was_created_meanwhile(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]
    manual = create_api(c, sid, gid, path="/health", name="手工建的")

    resp = approve(c, draft, gid)

    assert resp.status_code == 200
    assert resp.json()["api_id"] == manual["id"]
    assert c.get(f"/api/apis/{manual['id']}").json()["name"] == "健康检查"


def test_reject_requires_reason(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]

    assert c.post(f"/api/drafts/{draft['id']}/reject", json={"reason": "  "}).status_code == 422
    assert c.post(f"/api/drafts/{draft['id']}/reject", json={}).status_code == 422


def test_rejected_draft_shows_reason_and_is_not_published(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]

    resp = c.post(f"/api/drafts/{draft['id']}/reject", json={"reason": "这是网关接口，不归订单系统"})

    assert resp.status_code == 200
    after = drafts_of(c, doc["id"])[("GET", "/health")]
    assert after["status"] == "rejected"
    assert after["reject_reason"] == "这是网关接口，不归订单系统"
    assert after["reviewer"]["username"] == "owner"
    assert c.get("/api/search", params={"q": "health"}).json() == []


def test_reviewed_draft_cannot_be_reviewed_again(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("GET", "/health")]
    approve(c, draft, gid)

    assert approve(c, draft, gid).status_code == 409
    assert c.post(f"/api/drafts/{draft['id']}/reject", json={"reason": "x"}).status_code == 409


def test_review_queue_shows_pending_drafts_of_managed_systems(owned: dict, admin: TestClient) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    uploaded(c, sid, "pay-postman.json")
    other = create_system(admin, "用户中心")
    uploaded(admin, other["id"], "users-swagger2.json")

    owner_queue = c.get("/api/drafts", params={"status": "pending"}).json()
    admin_queue = admin.get("/api/drafts", params={"status": "pending"}).json()

    assert {d["system"]["name"] for d in owner_queue} == {"订单系统"}
    assert len(owner_queue) == 3
    assert len(admin_queue) == 6


def test_owner_cannot_review_other_systems_drafts(owned: dict, admin: TestClient) -> None:
    other = create_system(admin, "用户中心")
    group = create_group(admin, other["id"], "通用")
    doc = uploaded(admin, other["id"], "users-swagger2.json")
    draft = next(iter(drafts_of(admin, doc["id"]).values()))
    c = owned["client"]

    assert c.get(f"/api/drafts/{draft['id']}").status_code == 403
    assert approve(c, draft, group["id"]).status_code == 403
    assert c.post(f"/api/drafts/{draft['id']}/reject", json={"reason": "x"}).status_code == 403


def test_exported_openapi_reads_back_unchanged(owned: dict, admin: TestClient) -> None:
    """导出的 OpenAPI 再上传到另一个系统，内容保持一致（#8）。"""
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    original = create_api(
        c,
        sid,
        gid,
        method="POST",
        path="/orders/{id}/items",
        request_body={
            "content_type": "application/json",
            "description": "商品",
            "schema": {"type": "object", "properties": {"sku": {"type": "string"}}},
            "example": {"sku": "S1"},
        },
    )
    exported = c.get("/api/export", params={"scope": "api", "id": original["id"], "format": "openapi-yaml"}).content
    target = create_system(admin, "订单系统副本")
    create_group(admin, target["id"], "订单")

    resp = upload(admin, target["id"], "export.yaml", content=exported)
    [draft] = drafts_of(admin, resp.json()["id"]).values()

    keys = ("method", "path", "name", "description", "parameters", "request_body", "responses", "error_codes")
    assert {k: draft["content"][k] for k in keys} == {k: original[k] for k in keys}
    assert draft["group"]["name"] == "订单"


@pytest.mark.parametrize("fixture", ["orders-openapi3.yaml", "users-swagger2.json", "pay-postman.json"])
def test_every_fixture_round_trips_through_approval(owned: dict, fixture: str) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, fixture)

    for draft in drafts_of(c, doc["id"]).values():
        assert approve(c, draft, gid).status_code == 200
