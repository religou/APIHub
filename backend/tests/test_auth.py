from fastapi.testclient import TestClient

from apihub.app import create_app
from apihub.config import Settings
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME


def test_initial_admin_can_log_in_and_see_themselves(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})

    assert resp.status_code == 200
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == ADMIN_USERNAME
    assert me.json()["role"] == "platform_admin"


def test_session_cookie_is_http_only(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})

    assert "httponly" in resp.headers["set-cookie"].lower()


def test_wrong_password_is_rejected(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": "wrong"})

    assert resp.status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_user_is_rejected(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"username": "nobody", "password": ADMIN_PASSWORD})

    assert resp.status_code == 401


def test_logout_ends_the_session(admin: TestClient) -> None:
    assert admin.post("/api/auth/logout").status_code == 204

    assert admin.get("/api/auth/me").status_code == 401


def test_old_session_token_is_useless_after_logout(admin: TestClient) -> None:
    token = admin.cookies.get("apihub_session")
    admin.post("/api/auth/logout")

    admin.cookies.set("apihub_session", token)
    assert admin.get("/api/auth/me").status_code == 401


def test_api_requires_login(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401


def test_restart_does_not_duplicate_initial_admin(settings: Settings) -> None:
    with TestClient(create_app(settings)):
        pass
    with TestClient(create_app(settings)) as c:
        resp = c.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
        assert resp.status_code == 200


def test_restart_does_not_reset_changed_admin_password(settings: Settings) -> None:
    """初始管理员只在不存在时创建，已存在时不改动。"""
    other = settings.model_copy(update={"initial_admin_password": "another-password"})
    with TestClient(create_app(settings)):
        pass
    with TestClient(create_app(other)) as c:
        resp = c.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
        assert resp.status_code == 200


def test_frontend_routes_fall_back_to_index(client: TestClient) -> None:
    resp = client.get("/systems/123/apis")

    assert resp.status_code == 200
    assert "APIHub" in resp.text


def test_unknown_api_route_is_not_served_as_frontend(admin: TestClient) -> None:
    assert admin.get("/api/does-not-exist").status_code == 404
