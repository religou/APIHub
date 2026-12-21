"""测试基础设施：连接真实 MySQL，通过 HTTP 接口测试。

需要环境变量 APIHUB_TEST_DATABASE_URL（可写在 backend/.env.test），
指向一个可以随意清空的数据库，例如
mysql+pymysql://root:***@127.0.0.1:3306/apihub_test
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from apihub.app import create_app
from apihub.config import Settings
from apihub.db import Base
from apihub.migrate import upgrade_to_head

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin-pass-123"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file(Path(__file__).parent.parent / ".env.test")


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """每次测试运行使用独立的数据库（库名带进程号），并发运行互不干扰，结束后删除。"""
    url = os.environ.get("APIHUB_TEST_DATABASE_URL")
    if not url:
        pytest.exit("需要设置 APIHUB_TEST_DATABASE_URL 才能运行测试", returncode=2)
    parsed = make_url(url)
    db_name = f"{parsed.database}_{os.getpid()}"
    server = create_engine(parsed.set(database=""))
    with server.begin() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`"))
        conn.execute(text(f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    yield parsed.set(database=db_name).render_as_string(hide_password=False)
    with server.begin() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`"))
    server.dispose()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    eng = create_engine(database_url)
    upgrade_to_head(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def settings(database_url: str, engine: Engine, tmp_path: Path) -> Settings:
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in Base.metadata.sorted_tables:
            conn.execute(text(f"TRUNCATE TABLE `{table.name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html>APIHub</html>", encoding="utf-8")
    return Settings(
        database_url=database_url,
        secret_key="test-secret-key",
        initial_admin_username=ADMIN_USERNAME,
        initial_admin_password=ADMIN_PASSWORD,
        data_dir=tmp_path / "data",
        static_dir=static_dir,
    )


@pytest.fixture
def llm() -> object | None:
    """大模型接入层。默认不替换（未配置任何模型）；AI 相关的测试模块覆盖这个 fixture 注入 FakeLlm。"""
    return None


@pytest.fixture
def vector_client() -> Iterator[QdrantClient]:
    """内存模式的向量库，同一个测试里的所有客户端共享。"""
    qc = QdrantClient(":memory:")
    yield qc
    qc.close()


@pytest.fixture
def client(settings: Settings, llm, vector_client: QdrantClient) -> Iterator[TestClient]:
    with TestClient(create_app(settings, llm=llm, vector_client=vector_client)) as c:
        yield c


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    """已用初始平台管理员登录的客户端。"""
    login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
    return client


def login(client: TestClient, username: str, password: str) -> None:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text


def create_user(admin_client: TestClient, username: str, role: str, password: str = "password-123") -> dict:
    resp = admin_client.post(
        "/api/users",
        json={"username": username, "display_name": username, "password": password, "role": role},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def make_client(settings: Settings, llm, vector_client: QdrantClient) -> Iterator:
    """创建额外的、彼此独立的客户端，用于模拟不同用户同时登录。"""
    clients: list[TestClient] = []

    def factory(username: str | None = None, password: str = "password-123") -> TestClient:
        c = TestClient(create_app(settings, llm=llm, vector_client=vector_client))
        c.__enter__()
        clients.append(c)
        if username:
            login(c, username, password)
        return c

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


def create_system(admin_client: TestClient, name: str, owner_ids: list[int] | None = None) -> dict:
    resp = admin_client.post("/api/systems", json={"name": name, "description": "", "owner_ids": owner_ids or []})
    assert resp.status_code == 201, resp.text
    return resp.json()


def create_group(c: TestClient, system_id: int, name: str) -> dict:
    resp = c.post(f"/api/systems/{system_id}/groups", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def api_body(group_id: int, method: str = "GET", path: str = "/orders/{id}", **overrides: object) -> dict:
    body: dict = {
        "group_id": group_id,
        "method": method,
        "path": path,
        "name": "查询订单",
        "description": "按订单号查询订单详情",
        "parameters": [{"name": "id", "location": "path", "required": True, "type": "string", "description": "订单号"}],
        "request_body": None,
        "responses": [
            {
                "status": "200",
                "description": "成功",
                "content_type": "application/json",
                "schema": {"type": "object", "properties": {"id": {"type": "string"}}},
                "example": {"id": "A001"},
            }
        ],
        "error_codes": [{"code": "ORDER_NOT_FOUND", "message": "订单不存在", "description": ""}],
    }
    body.update(overrides)
    return body


def create_api(c: TestClient, system_id: int, group_id: int, **overrides: object) -> dict:
    resp = c.post(f"/api/systems/{system_id}/apis", json=api_body(group_id, **overrides))
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def owned(admin: TestClient, make_client) -> dict:
    """一个由 owner 负责的"订单系统"，带一个"订单"分组。"""
    owner = create_user(admin, "owner", "system_owner")
    system = create_system(admin, "订单系统", [owner["id"]])
    group = create_group(admin, system["id"], "订单")
    return {"system": system, "group": group, "client": make_client("owner")}
