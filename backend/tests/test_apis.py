from fastapi.testclient import TestClient

from tests.conftest import api_body, create_api, create_group, create_system, create_user


def test_owner_creates_api_and_viewer_reads_it(owned: dict, admin: TestClient, make_client) -> None:
    created = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])
    create_user(admin, "viewer", "viewer")

    detail = make_client("viewer").get(f"/api/apis/{created['id']}").json()

    assert detail["method"] == "GET"
    assert detail["path"] == "/orders/{id}"
    assert detail["name"] == "查询订单"
    assert detail["system"]["name"] == "订单系统"
    assert detail["group"]["name"] == "订单"
    assert detail["parameters"][0]["name"] == "id"
    assert detail["responses"][0]["example"] == {"id": "A001"}
    assert detail["error_codes"][0]["code"] == "ORDER_NOT_FOUND"
    assert detail["deprecated"] is False
    assert detail["ai_fields"] == []


def test_new_api_shows_up_in_the_tree(owned: dict) -> None:
    c = owned["client"]
    create_api(c, owned["system"]["id"], owned["group"]["id"])

    system = next(s for s in c.get("/api/systems").json() if s["id"] == owned["system"]["id"])

    apis = system["groups"][0]["apis"]
    assert [(a["method"], a["path"], a["name"]) for a in apis] == [("GET", "/orders/{id}", "查询订单")]


def test_method_and_path_are_normalised(owned: dict) -> None:
    created = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"], method="post", path="orders/")

    assert (created["method"], created["path"]) == ("POST", "/orders")


def test_same_method_and_path_in_same_system_conflicts(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid)

    resp = c.post(f"/api/systems/{sid}/apis", json=api_body(gid, method="get", path="/orders/{id}/"))
    assert resp.status_code == 409


def test_same_path_with_other_method_is_another_api(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid, method="GET")
    create_api(c, sid, gid, method="DELETE")


def test_same_method_and_path_in_other_system_is_fine(owned: dict, admin: TestClient) -> None:
    create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])
    other = create_system(admin, "用户中心")
    group = create_group(admin, other["id"], "通用")

    create_api(admin, other["id"], group["id"])


def test_owner_cannot_create_api_in_other_system(owned: dict, admin: TestClient) -> None:
    other = create_system(admin, "用户中心")
    group = create_group(admin, other["id"], "通用")

    resp = owned["client"].post(f"/api/systems/{other['id']}/apis", json=api_body(group["id"]))
    assert resp.status_code == 403


def test_viewer_cannot_create_api(owned: dict, admin: TestClient, make_client) -> None:
    create_user(admin, "viewer", "viewer")

    resp = make_client("viewer").post(f"/api/systems/{owned['system']['id']}/apis", json=api_body(owned["group"]["id"]))
    assert resp.status_code == 403


def test_group_must_belong_to_the_system(owned: dict, admin: TestClient) -> None:
    other = create_system(admin, "用户中心")
    foreign_group = create_group(admin, other["id"], "通用")

    resp = owned["client"].post(f"/api/systems/{owned['system']['id']}/apis", json=api_body(foreign_group["id"]))
    assert resp.status_code == 422


def test_invalid_method_is_rejected(owned: dict) -> None:
    resp = owned["client"].post(
        f"/api/systems/{owned['system']['id']}/apis", json=api_body(owned["group"]["id"], method="FETCH")
    )
    assert resp.status_code == 422


def test_creating_api_records_first_revision(owned: dict) -> None:
    created = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])

    revisions = owned["client"].get(f"/api/apis/{created['id']}/revisions").json()

    assert len(revisions) == 1
    assert revisions[0]["actor"]["username"] == "owner"
    assert revisions[0]["source_document_id"] is None
    assert revisions[0]["created_at"]


def test_group_with_apis_cannot_be_deleted(owned: dict) -> None:
    c = owned["client"]
    create_api(c, owned["system"]["id"], owned["group"]["id"])

    assert c.delete(f"/api/groups/{owned['group']['id']}").status_code == 409


def test_system_with_apis_cannot_be_deleted(owned: dict, admin: TestClient) -> None:
    create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])

    assert admin.delete(f"/api/systems/{owned['system']['id']}").status_code == 409


def test_missing_api_is_404(admin: TestClient) -> None:
    assert admin.get("/api/apis/999").status_code == 404
