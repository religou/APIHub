"""API 内容的结构，以及方法和路径的规范化。

手工编辑、源文档解析和 AI 整理都产出同一种 ApiContent，审核和发布都基于它。
"""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE")

# 可单独带 AI 生成标记的字段
CONTENT_FIELDS = ("name", "description", "parameters", "request_body", "responses", "error_codes")


def normalize_method(method: str) -> str:
    m = method.strip().upper()
    if m not in HTTP_METHODS:
        raise ValueError(f"不支持的 HTTP 方法：{method}")
    return m


def normalize_path(path: str) -> str:
    p = re.sub(r"\s+", "", path.strip())
    if not p.startswith("/"):
        p = "/" + p
    p = re.sub(r"/{2,}", "/", p)
    if len(p) > 1:
        p = p.rstrip("/")
    return p


class Parameter(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    location: Literal["path", "query", "header", "cookie"]
    required: bool = False
    type: str = "string"
    description: str = ""


class RequestBody(BaseModel):
    content_type: str = "application/json"
    description: str = ""
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    example: Any = None

    model_config = {"populate_by_name": True, "serialize_by_alias": True}


class Response(BaseModel):
    status: str = Field(min_length=1, max_length=10)
    description: str = ""
    content_type: str | None = None
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    example: Any = None

    model_config = {"populate_by_name": True, "serialize_by_alias": True}


class ErrorCode(BaseModel):
    code: str = Field(min_length=1, max_length=100)
    message: str = ""
    description: str = ""


class ApiContent(BaseModel):
    """一个 API 除归属（系统、分组）以外的全部内容。"""

    method: str
    path: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    parameters: list[Parameter] = []
    request_body: RequestBody | None = None
    responses: list[Response] = []
    error_codes: list[ErrorCode] = []

    @field_validator("method")
    @classmethod
    def _method(cls, v: str) -> str:
        return normalize_method(v)

    @field_validator("path")
    @classmethod
    def _path(cls, v: str) -> str:
        return normalize_path(v)

    def body(self) -> dict[str, Any]:
        """存入 Api.content 的部分。"""
        return self.model_dump(mode="json", include={"parameters", "request_body", "responses", "error_codes"})

    def snapshot(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
