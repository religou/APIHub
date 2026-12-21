"""已发布 API 的向量索引（Qdrant 嵌入模式，ADR 0001）。

只有已发布的 API 进入索引；发布、修改、移动、废弃后，目录模块记下变化的 API，
提交事务后由 ApiIndexer 重新向量化。向量化模型没有配置时不建索引。
"""

import logging
from collections.abc import Callable, Iterable

from qdrant_client import QdrantClient, models
from sqlalchemy import event, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from apihub.catalog.changes import pop_changed
from apihub.llm.client import Llm, LlmError, LlmNotConfigured
from apihub.models import Api

log = logging.getLogger(__name__)

COLLECTION = "apis"
EMBED_BATCH = 64


class VectorIndex:
    """对 Qdrant 的薄封装。客户端第一次使用时才创建，避免没有用到问答的进程占用数据目录。"""

    def __init__(self, client_factory: Callable[[], QdrantClient]) -> None:
        self._factory = client_factory
        self._client: QdrantClient | None = None

    @property
    def client(self) -> QdrantClient:
        if self._client is None:
            self._client = self._factory()
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _ensure(self, dim: int) -> None:
        if not self.client.collection_exists(COLLECTION):
            self.recreate(dim)

    def recreate(self, dim: int) -> None:
        if self.client.collection_exists(COLLECTION):
            self.client.delete_collection(COLLECTION)
        self.client.create_collection(
            COLLECTION, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE)
        )

    def upsert(self, points: list[tuple[int, list[float]]]) -> None:
        if not points:
            return
        self._ensure(len(points[0][1]))
        self.client.upsert(COLLECTION, [models.PointStruct(id=i, vector=v) for i, v in points])

    def delete(self, ids: Iterable[int]) -> None:
        ids = list(ids)
        if ids and self.client.collection_exists(COLLECTION):
            self.client.delete(COLLECTION, points_selector=models.PointIdsList(points=list(ids)))

    def search(self, vector: list[float], limit: int, min_score: float) -> list[int]:
        if not self.client.collection_exists(COLLECTION):
            return []
        result = self.client.query_points(COLLECTION, query=vector, limit=limit, score_threshold=min_score)
        return [int(p.id) for p in result.points]


def api_text(api: Api) -> str:
    """用于向量化的文本。"""
    params = "、".join(p.get("name", "") for p in api.content.get("parameters", []))
    lines = [
        f"{api.system.name} / {api.group.name}",
        f"{api.method} {api.path} {api.name}",
        api.description,
    ]
    if params:
        lines.append(f"参数：{params}")
    return "\n".join(line for line in lines if line)


class ApiIndexer:
    def __init__(self, factory: sessionmaker[Session], llm: Llm, index: VectorIndex) -> None:
        self.factory = factory
        self.llm = llm
        self.index = index

    def _load(self, db: Session, ids: Iterable[int] | None) -> list[Api]:
        q = select(Api).options(joinedload(Api.system), joinedload(Api.group)).order_by(Api.id)
        if ids is not None:
            q = q.where(Api.id.in_(list(ids)))
        return list(db.execute(q).scalars())

    def _embed(self, apis: list[Api]) -> list[tuple[int, list[float]]]:
        points: list[tuple[int, list[float]]] = []
        for start in range(0, len(apis), EMBED_BATCH):
            batch = apis[start : start + EMBED_BATCH]
            vectors = self.llm.embed([api_text(a) for a in batch])
            points += [(a.id, v) for a, v in zip(batch, vectors, strict=True)]
        return points

    def reindex(self, ids: set[int]) -> None:
        """重新向量化这些 API；已经不存在的从索引中删除。失败时只记日志，可以通过重建索引修复。"""
        if not ids or not self.llm.is_configured("embedding"):
            return
        try:
            with self.factory() as db:
                apis = self._load(db, ids)
                points = self._embed(apis)
            self.index.upsert(points)
            self.index.delete(ids - {a.id for a in apis})
        except (LlmError, LlmNotConfigured, ValueError) as e:
            log.warning("更新向量索引失败：%s", e)
        except Exception:
            log.exception("更新向量索引失败")

    def rebuild(self) -> int:
        with self.factory() as db:
            apis = self._load(db, None)
            points = self._embed(apis)
        if points:
            self.index.recreate(len(points[0][1]))
            self.index.upsert(points)
        elif self.index.client.collection_exists(COLLECTION):
            self.index.client.delete_collection(COLLECTION)
        return len(points)

    def install(self) -> None:
        """在会话工厂上注册事件：事务提交后重新索引变化的 API。"""

        @event.listens_for(self.factory, "after_commit")
        def _after_commit(session: Session) -> None:
            ids = pop_changed(session)
            if ids:
                self.reindex(ids)

        @event.listens_for(self.factory, "after_rollback")
        def _after_rollback(session: Session) -> None:
            if not session.in_transaction():
                pop_changed(session)
