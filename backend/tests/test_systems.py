from fastapi.testclient import TestClient

from tests.conftest import create_group, create_system, create_user


def _tree(c: TestClient) -> dict[str, dict]:
    return {s["name"]: s for s in c.get("/api/systems").json()}


def test_admin_creates_system_with_owners(admin: TestClient) -> None:
    alice = create_user(admin, "alice", "system_owner")
    bob = create_user(admin, "bob", "system_owner")

    created = create_system(admin, "订单系统", [alice["id"], bob["id"]])

    assert {o["username"] for o in created["owners"]} == {"alice", "bob"}


def test_everyone_sees_system_tree(admin: TestClient, make_client) -> None:
    create_user(admin, "viewer", "viewer")
    orders = create_system(admin, "订单系统")
    create_group(admin, orders["id"], "退款")
    create_group(admin, orders["id"], "下单")
    create_system(admin, "用户中心")

    tree = _tree(make_client("viewer"))

    assert set(tree) == {"订单系统", "用户中心"}
    assert {g["name"] for g in tree["订单系统"]["groups"]} == {"退款", "下单"}
    assert tree["用户中心"]["groups"] == []


def test_one_person_can_own_several_systems(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    create_system(admin, "订单系统", [alice["id"]])
    create_system(admin, "用户中心", [alice["id"]])
    create_system(admin, "支付系统")

    tree = _tree(make_client("alice"))

    assert {name for name, s in tree.items() if s["can_manage"]} == {"订单系统", "用户中心"}


def test_duplicate_system_name_conflicts(admin: TestClient) -> None:
    create_system(admin, "订单系统")

    resp = admin.post("/api/systems", json={"name": "订单系统", "description": "", "owner_ids": []})
    assert resp.status_code == 409


def test_only_system_owners_can_be_assigned(admin: TestClient) -> None:
    viewer = create_user(admin, "viewer", "viewer")

    resp = admin.post("/api/systems", json={"name": "订单系统", "description": "", "owner_ids": [viewer["id"]]})
    assert resp.status_code == 422


def test_admin_updates_system_and_owners(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    bob = create_user(admin, "bob", "system_owner")
    system = create_system(admin, "订单系统", [alice["id"]])

    resp = admin.patch(
        f"/api/systems/{system['id']}", json={"name": "订单中心", "description": "新描述", "owner_ids": [bob["id"]]}
    )

    assert resp.status_code == 200
    assert _tree(make_client("bob"))["订单中心"]["can_manage"] is True
    assert _tree(make_client("alice"))["订单中心"]["can_manage"] is False
    assert _tree(admin)["订单中心"]["description"] == "新描述"


def test_admin_deletes_empty_system_with_its_groups(admin: TestClient) -> None:
    system = create_system(admin, "订单系统")
    create_group(admin, system["id"], "退款")

    assert admin.delete(f"/api/systems/{system['id']}").status_code == 204

    assert _tree(admin) == {}


def test_only_admin_manages_systems(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    system = create_system(admin, "订单系统", [alice["id"]])
    c = make_client("alice")

    assert c.post("/api/systems", json={"name": "x", "description": "", "owner_ids": []}).status_code == 403
    assert c.patch(f"/api/systems/{system['id']}", json={"name": "y"}).status_code == 403
    assert c.delete(f"/api/systems/{system['id']}").status_code == 403


def test_owner_manages_groups_in_own_system(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    system = create_system(admin, "订单系统", [alice["id"]])
    c = make_client("alice")

    group = create_group(c, system["id"], "退款")
    assert c.patch(f"/api/groups/{group['id']}", json={"name": "售后"}).status_code == 200
    assert [g["name"] for g in _tree(c)["订单系统"]["groups"]] == ["售后"]
    assert c.delete(f"/api/groups/{group['id']}").status_code == 204
    assert _tree(c)["订单系统"]["groups"] == []


def test_owner_cannot_touch_groups_of_other_systems(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    create_system(admin, "订单系统", [alice["id"]])
    other = create_system(admin, "用户中心")
    group = create_group(admin, other["id"], "登录")
    c = make_client("alice")

    assert c.post(f"/api/systems/{other['id']}/groups", json={"name": "x"}).status_code == 403
    assert c.patch(f"/api/groups/{group['id']}", json={"name": "y"}).status_code == 403
    assert c.delete(f"/api/groups/{group['id']}").status_code == 403


def test_owner_demoted_to_viewer_loses_management(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "system_owner")
    system = create_system(admin, "订单系统", [alice["id"]])
    admin.patch(f"/api/users/{alice['id']}", json={"role": "viewer"})
    c = make_client("alice")

    assert _tree(c)["订单系统"]["can_manage"] is False
    assert c.post(f"/api/systems/{system['id']}/groups", json={"name": "x"}).status_code == 403


def test_viewer_cannot_manage_groups(admin: TestClient, make_client) -> None:
    create_user(admin, "viewer", "viewer")
    system = create_system(admin, "订单系统")

    assert make_client("viewer").post(f"/api/systems/{system['id']}/groups", json={"name": "x"}).status_code == 403


def test_duplicate_group_name_in_same_system_conflicts(admin: TestClient) -> None:
    a = create_system(admin, "订单系统")
    b = create_system(admin, "用户中心")
    create_group(admin, a["id"], "通用")

    assert admin.post(f"/api/systems/{a['id']}/groups", json={"name": "通用"}).status_code == 409
    create_group(admin, b["id"], "通用")


def test_missing_system_or_group_is_404(admin: TestClient) -> None:
    assert admin.patch("/api/systems/999", json={"name": "x"}).status_code == 404
    assert admin.post("/api/systems/999/groups", json={"name": "x"}).status_code == 404
    assert admin.delete("/api/groups/999").status_code == 404
