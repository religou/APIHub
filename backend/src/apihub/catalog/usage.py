"""系统和分组是否还有 API。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from apihub.models import Api


def system_has_apis(db: Session, system_id: int) -> bool:
    return db.execute(select(Api.id).where(Api.system_id == system_id).limit(1)).first() is not None


def group_has_apis(db: Session, group_id: int) -> bool:
    return db.execute(select(Api.id).where(Api.group_id == group_id).limit(1)).first() is not None
