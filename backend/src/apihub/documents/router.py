from datetime import datetime
from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from apihub.auth.current_user import CurrentUser
from apihub.auth.permissions import can_manage_system, ensure_can_manage_system, ensure_not_viewer
from apihub.catalog.systems import get_system
from apihub.deps import DbSession
from apihub.documents.processing import process_document
from apihub.documents.storage import DocumentStorage
from apihub.models import DocumentStatus, Draft, DraftStatus, Role, SourceDocument, User, system_owners
from apihub.parsing.text import TEXT_SUFFIXES
from apihub.schemas import ActorOut, Ref

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_SUFFIXES = {".json", ".yaml", ".yml"} | TEXT_SUFFIXES
MAX_SIZE = 20 * 1024 * 1024


class DocumentOut(BaseModel):
    id: int
    filename: str
    size: int
    system: Ref | None
    uploader: ActorOut | None
    status: DocumentStatus
    is_complete: bool
    error: str | None
    item_errors: list[str]
    draft_count: int
    pending_count: int
    can_manage: bool
    created_at: datetime
    processed_at: datetime | None


def _storage(request: Request) -> DocumentStorage:
    storage: DocumentStorage = request.app.state.storage
    return storage


def can_manage_document(user: User, doc: SourceDocument) -> bool:
    if user.role == Role.platform_admin:
        return True
    return doc.system is not None and can_manage_system(user, doc.system)


def _out(db: DbSession, doc: SourceDocument, user: User) -> DocumentOut:
    rows = db.execute(
        select(Draft.status, func.count()).where(Draft.source_document_id == doc.id).group_by(Draft.status)
    ).all()
    counts = {s: n for s, n in rows}
    return DocumentOut(
        id=doc.id,
        filename=doc.filename,
        size=doc.size,
        system=Ref.model_validate(doc.system) if doc.system else None,
        uploader=ActorOut.model_validate(doc.uploader) if doc.uploader else None,
        status=doc.status,
        is_complete=doc.is_complete,
        error=doc.error,
        item_errors=list(doc.item_errors),
        draft_count=sum(counts.values()),
        pending_count=counts.get(DraftStatus.pending, 0),
        can_manage=can_manage_document(user, doc),
        created_at=doc.created_at,
        processed_at=doc.processed_at,
    )


def get_document(db: DbSession, document_id: int) -> SourceDocument:
    doc = db.get(SourceDocument, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "源文档不存在")
    return doc


def _schedule(request: Request, tasks: BackgroundTasks, doc: SourceDocument) -> None:
    state = request.app.state
    tasks.add_task(process_document, state.session_factory, _storage(request), state.llm, doc.id)


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def upload(
    request: Request,
    tasks: BackgroundTasks,
    db: DbSession,
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    system_id: Annotated[int | None, Form()] = None,
    is_complete: Annotated[bool, Form()] = False,
) -> DocumentOut:
    ensure_not_viewer(user)
    system = None
    if system_id is not None:
        system = get_system(db, system_id)
        ensure_can_manage_system(user, system)
    elif is_complete:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "标明为完整文档时必须指定系统")
    elif user.role != Role.platform_admin:
        # 只有平台管理员可以不指定系统，由 AI 判断归属
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "请选择源文档所属的系统")
    filename = PurePath(file.filename or "document").name
    suffix = PurePath(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"不支持的文件类型 {suffix or '（无扩展名）'}")
    data = file.file.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "文件不能超过 20 MB")
    doc = SourceDocument(
        filename=filename,
        storage_key=_storage(request).save(data, suffix),
        size=len(data),
        system_id=system.id if system else None,
        uploader_id=user.id,
        status=DocumentStatus.processing,
        is_complete=is_complete,
        item_errors=[],
    )
    db.add(doc)
    db.commit()
    _schedule(request, tasks, doc)
    return _out(db, doc, user)


@router.get("", response_model=list[DocumentOut])
def list_documents(db: DbSession, user: CurrentUser) -> list[DocumentOut]:
    ensure_not_viewer(user)
    q = select(SourceDocument).order_by(SourceDocument.id.desc())
    if user.role != Role.platform_admin:
        managed = select(system_owners.c.system_id).where(system_owners.c.user_id == user.id)
        q = q.where(or_(SourceDocument.uploader_id == user.id, SourceDocument.system_id.in_(managed)))
    return [_out(db, d, user) for d in db.execute(q).scalars()]


@router.get("/{document_id}", response_model=DocumentOut)
def read_document(document_id: int, db: DbSession, user: CurrentUser) -> DocumentOut:
    return _out(db, get_document(db, document_id), user)


@router.get("/{document_id}/file")
def download(document_id: int, request: Request, db: DbSession, _: CurrentUser) -> Response:
    doc = get_document(db, document_id)
    data = _storage(request).read(doc.storage_key)
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.filename)}"},
    )


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def reprocess(
    document_id: int, request: Request, tasks: BackgroundTasks, db: DbSession, user: CurrentUser
) -> DocumentOut:
    doc = get_document(db, document_id)
    if not can_manage_document(user, doc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不能管理这个源文档")
    if doc.status == DocumentStatus.processing:
        raise HTTPException(status.HTTP_409_CONFLICT, "源文档正在整理中")
    doc.status, doc.error = DocumentStatus.processing, None
    db.commit()
    _schedule(request, tasks, doc)
    return _out(db, doc, user)
