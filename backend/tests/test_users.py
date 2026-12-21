import pytest
from fastapi.testclient import TestClient

from tests.conftest import create_user


def test_admin_creates_user_who_can_log_in(admin: TestClient, make_client) -> None:
    created = create_user(admin, "alice", "viewer")

    assert created["role"] == "viewer"
    alice = make_client("alice")
    assert alice.get("/api/auth/me").json()["username"] == "alice"


def test_user_list_shows_created_users(admin: TestClient) -> None:
    create_user(admin, "alice", "viewer")
    create_user(admin, "bob", "system_owner")

    names = {u["username"]: u["role"] for u in admin.get("/api/users").json()}
    assert names == {"admin": "platform_admin", "alice": "viewer", "bob": "system_owner"}


def test_duplicate_username_conflicts(admin: TestClient) -> None:
    create_user(admin, "alice", "viewer")

    resp = admin.post(
        "/api/users", json={"username": "alice", "display_name": "x", "password": "password-123", "role": "viewer"}
    )
    assert resp.status_code == 409


def test_short_password_is_rejected(admin: TestClient) -> None:
    resp = admin.post(
        "/api/users", json={"username": "alice", "display_name": "a", "password": "123", "role": "viewer"}
    )
    assert resp.status_code == 422


def test_admin_changes_role(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "viewer")

    resp = admin.patch(f"/api/users/{alice['id']}", json={"role": "system_owner"})

    assert resp.status_code == 200
    assert make_client("alice").get("/api/auth/me").json()["role"] == "system_owner"


def test_deactivated_user_cannot_log_in_and_is_logged_out(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "viewer")
    alice_client = make_client("alice")

    admin.patch(f"/api/users/{alice['id']}", json={"is_active": False})

    assert alice_client.get("/api/auth/me").status_code == 401
    resp = make_client().post("/api/auth/login", json={"username": "alice", "password": "password-123"})
    assert resp.status_code == 401


def test_reactivated_user_can_log_in_again(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "viewer")
    admin.patch(f"/api/users/{alice['id']}", json={"is_active": False})

    admin.patch(f"/api/users/{alice['id']}", json={"is_active": True})

    assert make_client("alice").get("/api/auth/me").status_code == 200


def test_admin_cannot_deactivate_or_demote_themselves(admin: TestClient) -> None:
    me = admin.get("/api/auth/me").json()

    assert admin.patch(f"/api/users/{me['id']}", json={"is_active": False}).status_code == 409
    assert admin.patch(f"/api/users/{me['id']}", json={"role": "viewer"}).status_code == 409


def test_admin_resets_password(admin: TestClient, make_client) -> None:
    alice = create_user(admin, "alice", "viewer")
    old_session = make_client("alice")

    resp = admin.post(f"/api/users/{alice['id']}/reset-password", json={"password": "brand-new-pass"})

    assert resp.status_code == 204
    assert old_session.get("/api/auth/me").status_code == 401
    make_client("alice", "brand-new-pass")


def test_user_changes_own_password(admin: TestClient, make_client) -> None:
    create_user(admin, "alice", "viewer")
    alice = make_client("alice")

    resp = alice.post("/api/auth/password", json={"old_password": "password-123", "new_password": "changed-pass"})

    assert resp.status_code == 204
    make_client("alice", "changed-pass")
    assert alice.get("/api/auth/me").status_code == 200, "修改密码的当前会话保持登录"


def test_changing_own_password_requires_old_password(admin: TestClient, make_client) -> None:
    create_user(admin, "alice", "viewer")
    alice = make_client("alice")

    resp = alice.post("/api/auth/password", json={"old_password": "wrong", "new_password": "changed-pass"})

    assert resp.status_code == 400


def test_missing_user_is_404(admin: TestClient) -> None:
    assert admin.patch("/api/users/9999", json={"role": "viewer"}).status_code == 404


@pytest.mark.parametrize("role", ["viewer", "system_owner"])
def test_non_admins_cannot_manage_users(admin: TestClient, make_client, role: str) -> None:
    target = create_user(admin, "target", "viewer")
    create_user(admin, "someone", role)
    c = make_client("someone")

    assert c.get("/api/users").status_code == 403
    assert (
        c.post(
            "/api/users", json={"username": "x", "display_name": "x", "password": "password-123", "role": "viewer"}
        ).status_code
        == 403
    )
    assert c.patch(f"/api/users/{target['id']}", json={"role": "platform_admin"}).status_code == 403
    assert c.post(f"/api/users/{target['id']}/reset-password", json={"password": "password-999"}).status_code == 403


def test_anonymous_cannot_manage_users(client: TestClient) -> None:
    assert client.get("/api/users").status_code == 401
