from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from qdrant_client import QdrantClient

from apihub.auth.bootstrap import ensure_initial_admin
from apihub.auth.router import router as auth_router
from apihub.catalog.apis_router import router as apis_router
from apihub.catalog.export import router as export_router
from apihub.catalog.search import router as search_router
from apihub.catalog.systems import router as systems_router
from apihub.config import Settings, get_settings
from apihub.db import make_engine, make_session_factory
from apihub.documents.drafts import router as drafts_router
from apihub.documents.hints import router as hints_router
from apihub.documents.processing import fail_interrupted
from apihub.documents.router import router as documents_router
from apihub.documents.storage import LocalStorage
from apihub.llm.client import ConfiguredLlm, Llm
from apihub.llm.crypto import SecretBox
from apihub.llm.router import router as llm_router
from apihub.migrate import upgrade_to_head
from apihub.qa.index import ApiIndexer, VectorIndex
from apihub.qa.router import router as qa_router
from apihub.users.router import router as users_router


def create_app(
    settings: Settings | None = None,
    *,
    llm: Llm | None = None,
    llm_transport: httpx.BaseTransport | None = None,
    vector_client: QdrantClient | None = None,
) -> FastAPI:
    """创建应用。

    llm：替换大模型接入层（测试用假实现）；llm_transport：替换访问大模型服务的 HTTP 传输层；
    vector_client：替换向量库客户端（测试用内存模式，多个应用实例共享）。
    """
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    secret_box = SecretBox(settings.secret_key)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        upgrade_to_head(engine)
        with session_factory() as db:
            ensure_initial_admin(db, settings)
            fail_interrupted(db)
        yield
        if vector_client is None:
            vector_index.close()
        engine.dispose()

    app = FastAPI(title="APIHub", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = LocalStorage(Path(settings.data_dir) / "documents")
    app.state.secret_box = secret_box
    app.state.llm_transport = llm_transport
    app.state.llm = llm or ConfiguredLlm(session_factory, secret_box, llm_transport)
    qdrant_path = Path(settings.data_dir) / "qdrant"
    vector_index = VectorIndex(lambda: vector_client or QdrantClient(path=str(qdrant_path)))
    indexer = ApiIndexer(session_factory, app.state.llm, vector_index)
    indexer.install()
    app.state.vector_index = vector_index
    app.state.indexer = indexer

    api = APIRouter(prefix="/api")
    for router in (
        auth_router,
        users_router,
        systems_router,
        apis_router,
        search_router,
        export_router,
        documents_router,
        drafts_router,
        hints_router,
        qa_router,
        llm_router,
    ):
        api.include_router(router)
    app.include_router(api)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_not_found(rest: str) -> None:
        raise HTTPException(404, "接口不存在")

    if settings.static_dir and Path(settings.static_dir).is_dir():
        _mount_frontend(app, Path(settings.static_dir))
    return app


def _mount_frontend(app: FastAPI, static_dir: Path) -> None:
    assets = static_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    index = static_dir / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)
