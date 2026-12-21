"""跨模块共用的请求/响应结构。"""

from pydantic import BaseModel, Field

from apihub.models import Role

Password = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: Role
    is_active: bool

    model_config = {"from_attributes": True}
