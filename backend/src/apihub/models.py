import enum
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Enum, ForeignKey, String, Table, Text, UniqueConstraint, func
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apihub.db import Base


class Role(enum.StrEnum):
    platform_admin = "platform_admin"
    system_owner = "system_owner"
    viewer = "viewer"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=32))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AuthSession(Base):
    """登录会话。数据库里只存令牌的哈希。"""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


system_owners = Table(
    "system_owners",
    Base.metadata,
    Column("system_id", ForeignKey("systems.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


class System(Base):
    __tablename__ = "systems"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    owners: Mapped[list[User]] = relationship(secondary=system_owners, order_by=User.id)
    groups: Mapped[list["Group"]] = relationship(
        back_populates="system", order_by="Group.id", cascade="all, delete-orphan"
    )


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("system_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    system: Mapped[System] = relationship(back_populates="groups")


class RevisionKind(enum.StrEnum):
    created = "created"
    updated = "updated"
    moved = "moved"
    deprecated = "deprecated"
    undeprecated = "undeprecated"


class Api(Base):
    """一个 HTTP 接口。同一系统内方法加路径唯一（ADR 0002）。"""

    __tablename__ = "apis"
    __table_args__ = (UniqueConstraint("system_id", "method", "path", name="uq_api_identity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(500))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # parameters / request_body / responses / error_codes
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    # 由 AI 生成、未经人工修改的字段名
    ai_fields: Mapped[list[str]] = mapped_column(JSON)
    deprecated: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    system: Mapped[System] = relationship()
    group: Mapped[Group] = relationship()


class Revision(Base):
    """API 已发布内容的一次变更记录，保存变更后的完整快照。"""

    __tablename__ = "revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_id: Mapped[int] = mapped_column(ForeignKey("apis.id", ondelete="CASCADE"), index=True)
    kind: Mapped[RevisionKind] = mapped_column(Enum(RevisionKind, native_enum=False, length=20))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    source_document_id: Mapped[int | None] = mapped_column(index=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), server_default=func.now(6))

    actor: Mapped[User | None] = relationship()


class DocumentStatus(enum.StrEnum):
    processing = "processing"
    completed = "completed"
    failed = "failed"


class SourceDocument(Base):
    """管理员上传的原始接口资料。"""

    __tablename__ = "source_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255))
    size: Mapped[int]
    # 上传时指定的系统；为空表示由 AI 判断归属
    system_id: Mapped[int | None] = mapped_column(ForeignKey("systems.id", ondelete="SET NULL"), index=True)
    uploader_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[DocumentStatus] = mapped_column(Enum(DocumentStatus, native_enum=False, length=20))
    # 上传者声明这是该系统的完整文档；只有完整文档才会生成废弃提示
    is_complete: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None] = mapped_column(Text)
    # 部分条目无法解析时的说明，不影响其他条目
    item_errors: Mapped[list[str]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)

    system: Mapped[System | None] = relationship()
    uploader: Mapped[User | None] = relationship()


class DraftKind(enum.StrEnum):
    new = "new"
    update = "update"


class DraftStatus(enum.StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    superseded = "superseded"


class Draft(Base):
    """AI 整理产出、尚未经人工确认的 API 内容。"""

    __tablename__ = "drafts"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_document_id: Mapped[int] = mapped_column(ForeignKey("source_documents.id", ondelete="CASCADE"), index=True)
    # 为空表示未归属
    system_id: Mapped[int | None] = mapped_column(ForeignKey("systems.id", ondelete="SET NULL"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"))
    # AI 提议新建的分组名（group_id 为空时生效）
    proposed_group: Mapped[str | None] = mapped_column(String(100))
    # 匹配到的已发布 API
    api_id: Mapped[int | None] = mapped_column(ForeignKey("apis.id", ondelete="SET NULL"))
    kind: Mapped[DraftKind] = mapped_column(Enum(DraftKind, native_enum=False, length=10))
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(500))
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    ai_fields: Mapped[list[str]] = mapped_column(JSON)
    status: Mapped[DraftStatus] = mapped_column(Enum(DraftStatus, native_enum=False, length=20), index=True)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), server_default=func.now(6))

    document: Mapped[SourceDocument] = relationship()
    system: Mapped[System | None] = relationship()
    group: Mapped[Group | None] = relationship()
    reviewer: Mapped[User | None] = relationship()


class LlmConfig(Base):
    """大模型配置。对话模型（chat）和向量化模型（embedding）各一条。"""

    __tablename__ = "llm_configs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), unique=True)
    base_url: Mapped[str] = mapped_column(String(500))
    model: Mapped[str] = mapped_column(String(200))
    # 用主密钥加密后的密钥；为空表示不需要密钥
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class HintStatus(enum.StrEnum):
    pending = "pending"
    accepted = "accepted"
    dismissed = "dismissed"


class DeprecationHint(Base):
    """完整文档里不再包含某个已发布 API 时给出的提示，由人决定是否设为已废弃。"""

    __tablename__ = "deprecation_hints"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_id: Mapped[int] = mapped_column(ForeignKey("apis.id", ondelete="CASCADE"), index=True)
    source_document_id: Mapped[int] = mapped_column(ForeignKey("source_documents.id", ondelete="CASCADE"))
    status: Mapped[HintStatus] = mapped_column(Enum(HintStatus, native_enum=False, length=20), index=True)
    handled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    api: Mapped[Api] = relationship()
    handled_by: Mapped[User | None] = relationship()
