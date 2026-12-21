from fastapi.testclient import TestClient

from tests.conftest import api_body, create_api, create_group, create_system, create_user


def _edit(c: TestClient, api: dict, **changes: object) -> object:
    body = api_body(api["group"]["id"], method=api["method"], path=api["path"])
    body.pop("group_id")
    body.update(changes)
    return c.put(f"/api/apis/{api['id']}", json=body)


def _revisions(c: TestClient, api_id: int) -> list[dict]:
    return c.get(f"/api/apis/{api_id}/revisions").json()


def test_edit_takes_effect_immediately_and_records_revision(owned: dict) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"])

    resp = _edit(c, api, name="查询订单详情", description="新的描述")

    assert resp.status_code == 200
    detail = c.get(f"/api/apis/{api['id']}").json()
    assert (detail["name"], detail["description"]) == ("查询订单详情", "新的描述")
    revisions = _revisions(c, api["id"])
    assert [r["kind"] for r in revisions] == ["updated", "created"]


def test_revision_lists_what_changed(owned: dict) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"])

    _edit(c, api, name="查询订单详情", error_codes=[])

    latest = _revisions(c, api["id"])[0]
    changed = {ch["field"]: ch for ch in latest["changes"]}
    assert set(changed) == {"name", "error_codes"}
    assert changed["name"]["before"] == "查询订单"
    assert changed["name"]["after"] == "查询订单详情"


def test_first_revision_has_no_changes_list(owned: dict) -> None:
    api = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])

    assert _revisions(owned["client"], api["id"])[0]["changes"] == []


def test_change_path_keeps_identity_and_history(owned: dict) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"])

    resp = _edit(c, api, path="/orders/{orderId}")

    assert resp.status_code == 200
    assert resp.json()["id"] == api["id"]
    assert resp.json()["path"] == "/orders/{orderId}"
    assert len(_revisions(c, api["id"])) == 2


def test_change_path_onto_existing_api_is_rejected(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    api = create_api(c, sid, gid, path="/orders/{id}")
    create_api(c, sid, gid, path="/orders")

    resp = _edit(c, api, path="/orders/")

    assert resp.status_code == 409
    assert c.get(f"/api/apis/{api['id']}").json()["path"] == "/orders/{id}"
    assert len(_revisions(c, api["id"])) == 1


def test_editing_by_non_owner_is_forbidden(owned: dict, admin: TestClient, make_client) -> None:
    api = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])
    create_user(admin, "viewer", "viewer")
    create_user(admin, "other", "system_owner")

    assert _edit(make_client("viewer"), api, name="x").status_code == 403
    assert _edit(make_client("other"), api, name="x").status_code == 403


def test_admin_can_edit_any_api(owned: dict, admin: TestClient) -> None:
    api = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])

    assert _edit(admin, api, name="管理员改的").status_code == 200


def test_move_within_system(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    api = create_api(c, sid, owned["group"]["id"])
    refunds = create_group(c, sid, "退款")

    resp = c.post(f"/api/apis/{api['id']}/move", json={"group_id": refunds["id"]})

    assert resp.status_code == 200
    assert c.get(f"/api/apis/{api['id']}").json()["group"]["name"] == "退款"
    assert _revisions(c, api["id"])[0]["kind"] == "moved"


def test_move_to_other_system_is_rejected(owned: dict, admin: TestClient) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"])
    other = create_system(admin, "用户中心")
    foreign = create_group(admin, other["id"], "通用")

    resp = admin.post(f"/api/apis/{api['id']}/move", json={"group_id": foreign["id"]})

    assert resp.status_code == 422
    assert c.get(f"/api/apis/{api['id']}").json()["group"]["id"] == owned["group"]["id"]


def test_moved_api_frees_old_group_for_deletion(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    api = create_api(c, sid, owned["group"]["id"])
    other = create_group(c, sid, "退款")
    c.post(f"/api/apis/{api['id']}/move", json={"group_id": other["id"]})

    assert c.delete(f"/api/groups/{owned['group']['id']}").status_code == 204


def test_deprecate_and_undeprecate(owned: dict) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"])

    assert c.post(f"/api/apis/{api['id']}/deprecation", json={"deprecated": True}).status_code == 200
    assert c.get(f"/api/apis/{api['id']}").json()["deprecated"] is True
    c.post(f"/api/apis/{api['id']}/deprecation", json={"deprecated": False})

    assert c.get(f"/api/apis/{api['id']}").json()["deprecated"] is False
    assert [r["kind"] for r in _revisions(c, api["id"])] == ["undeprecated", "deprecated", "created"]


def test_deprecated_apis_are_listed_last_in_tree(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    old = create_api(c, sid, gid, path="/a-old", name="旧接口")
    create_api(c, sid, gid, path="/b-new", name="新接口")
    c.post(f"/api/apis/{old['id']}/deprecation", json={"deprecated": True})

    system = next(s for s in c.get("/api/systems").json() if s["id"] == sid)

    assert [(a["name"], a["deprecated"]) for a in system["groups"][0]["apis"]] == [("新接口", False), ("旧接口", True)]


def test_viewer_cannot_move_or_deprecate(owned: dict, admin: TestClient, make_client) -> None:
    api = create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])
    create_user(admin, "viewer", "viewer")
    v = make_client("viewer")

    assert v.post(f"/api/apis/{api['id']}/move", json={"group_id": owned["group"]["id"]}).status_code == 403
    assert v.post(f"/api/apis/{api['id']}/deprecation", json={"deprecated": True}).status_code == 403
