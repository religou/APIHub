"""记录一次事务中哪些已发布 API 发生了变化，供提交后更新向量索引。"""

from sqlalchemy.orm import Session

CHANGED_KEY = "changed_api_ids"


def mark_changed(db: Session, api_id: int) -> None:
    changed: set[int] = db.info.setdefault(CHANGED_KEY, set())
    changed.add(api_id)


def pop_changed(db: Session) -> set[int]:
    changed: set[int] = db.info.pop(CHANGED_KEY, set())
    return changed
