"""关键词搜索：按路径、名称、描述查已发布的 API，直接查 MySQL，不经过 AI。"""

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from apihub.auth.current_user import CurrentUser
from apihub.deps import DbSession
from apihub.models import Api

router = APIRouter(tags=["search"])

MAX_RESULTS = 50


class Ref(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class SearchHit(BaseModel):
    id: int
    method: str
    path: str
    name: str
    description: str
    deprecated: bool
    system: Ref
    group: Ref

    model_config = {"from_attributes": True}


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped.lower()}%"


@router.get("/search", response_model=list[SearchHit])
def search(db: DbSession, _: CurrentUser, q: str = Query(max_length=200)) -> list[Api]:
    q = q.strip()
    if not q:
        return []
    pattern = _like_pattern(q)
    return list(
        db.execute(
            select(Api)
            .options(joinedload(Api.system), joinedload(Api.group))
            .where(
                or_(
                    func.lower(Api.path).like(pattern, escape="\\"),
                    func.lower(Api.name).like(pattern, escape="\\"),
                    func.lower(Api.description).like(pattern, escape="\\"),
                )
            )
            .order_by(Api.deprecated, Api.system_id, Api.path, Api.method)
            .limit(MAX_RESULTS)
        ).scalars()
    )
