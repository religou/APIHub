"""系统和分组是否还有 API。API 表在后续任务中加入后，这里改为真实查询。"""

from sqlalchemy.orm import Session


def system_has_apis(db: Session, system_id: int) -> bool:
    return False


def group_has_apis(db: Session, group_id: int) -> bool:
    return False
