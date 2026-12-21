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
def database_url() -> str:
    url = os.environ.get("APIHUB_TEST_DATABASE_URL")
    if not url:
        pytest.exit("需要设置 APIHUB_TEST_DATABASE_URL 才能运行测试", returncode=2)
    parsed = make_url(url)
    server = create_engine(parsed.set(database=""))
    with server.begin() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS `{parsed.database}`"))
        conn.execute(
            text(f"CREATE DATABASE `{parsed.database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        )
    server.dispose()
    return url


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
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    """已用初始平台管理员登录的客户端。"""
    login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
    return client


def login(client: TestClient, username: str, password: str) -> None:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
