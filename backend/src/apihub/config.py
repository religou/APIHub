from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """平台配置，全部来自环境变量（前缀 APIHUB_）。"""

    model_config = SettingsConfigDict(env_prefix="APIHUB_", env_file=".env", extra="ignore")

    database_url: str
    # 用于加密大模型密钥等敏感配置的主密钥
    secret_key: str
    initial_admin_username: str = "admin"
    initial_admin_password: str | None = None
    # 源文档与向量数据所在目录
    data_dir: Path = Path("data")
    # 前端构建产物目录；不存在时不提供前端页面
    static_dir: Path | None = None
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False
    # AI 问答检索时的最低相似度，低于它的 API 不作为候选
    qa_min_score: float = 0.3


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
