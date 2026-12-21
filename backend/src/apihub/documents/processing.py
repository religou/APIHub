"""源文档整理：解析源文档，生成草稿。在后台执行。"""

import logging
from datetime import datetime
from pathlib import PurePath

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from apihub.catalog.service import find_by_identity
from apihub.curation.extraction import extract_apis
from apihub.curation.grouping import CurationItem, curate
from apihub.curation.routing import route_systems
from apihub.documents.hints import create_hints
from apihub.documents.storage import DocumentStorage
from apihub.llm.client import Llm
from apihub.models import DocumentStatus, Draft, DraftKind, DraftStatus, SourceDocument, System
from apihub.parsing.structured import DocumentFormatError, ParsedApi, ParseResult, parse_structured
from apihub.parsing.text import TEXT_SUFFIXES, extract_text

log = logging.getLogger(__name__)

RESTART_ERROR = "服务重启，整理被中断，请重新触发整理"


def fail_interrupted(db: Session) -> None:
    """服务启动时调用：上次没整理完的源文档标记为整理失败。"""
    db.execute(
        update(SourceDocument)
        .where(SourceDocument.status == DocumentStatus.processing)
        .values(status=DocumentStatus.failed, error=RESTART_ERROR, processed_at=datetime.now())
    )
    db.commit()


def parse_document(llm: Llm, data: bytes, suffix: str) -> ParseResult:
    """结构化规范由程序解析；Word、PDF、Markdown 先提取文本，再由 AI 提取 API。"""
    if suffix in TEXT_SUFFIXES:
        return extract_apis(llm, extract_text(data, suffix))
    return parse_structured(data)


def supersede_pending(db: Session, system_id: int, method: str, path: str) -> None:
    """同一个 API 出现新草稿时，更早的待审草稿被取代。"""
    db.execute(
        update(Draft)
        .where(
            Draft.system_id == system_id,
            Draft.method == method,
            Draft.path == path,
            Draft.status == DraftStatus.pending,
        )
        .values(status=DraftStatus.superseded)
    )


def _drafts_for_system(db: Session, doc: SourceDocument, system: System, apis: list[ParsedApi], llm: Llm) -> list[str]:
    groups = {g.name: g for g in system.groups}
    items = [
        CurationItem(
            content=p.content,
            group_hint=p.group_hint,
            group_name=p.group_hint if p.group_hint in groups else None,
        )
        for p in apis
    ]
    notes = curate(llm, system.name, list(groups), items)
    for item in items:
        c = item.content
        supersede_pending(db, system.id, c.method, c.path)
        api = find_by_identity(db, system.id, c.method, c.path)
        group = groups.get(item.group_name) if item.group_name else None
        db.add(
            Draft(
                source_document_id=doc.id,
                system_id=system.id,
                group_id=group.id if group else None,
                proposed_group=item.proposed_group if group is None else None,
                api_id=api.id if api else None,
                kind=DraftKind.update if api else DraftKind.new,
                method=c.method,
                path=c.path,
                content=c.snapshot(),
                ai_fields=sorted(item.ai_fields),
                status=DraftStatus.pending,
            )
        )
    return notes


def _unassigned_drafts(db: Session, doc: SourceDocument, apis: list[ParsedApi]) -> None:
    for p in apis:
        c = p.content
        db.add(
            Draft(
                source_document_id=doc.id,
                system_id=None,
                group_id=None,
                proposed_group=None,
                api_id=None,
                kind=DraftKind.new,
                method=c.method,
                path=c.path,
                content=c.snapshot(),
                ai_fields=[],
                status=DraftStatus.pending,
            )
        )


def create_drafts(db: Session, doc: SourceDocument, result: ParseResult, llm: Llm) -> list[str]:
    """为解析结果生成草稿，返回要记在源文档上的提示。

    源文档里已有相同身份的草稿时跳过（重新整理时去重）。没有指定系统时由 AI 判断归属，
    判断不出来的进入未归属区。大模型已配置时由 AI 分组和补全。
    """
    seen: set[tuple[str, str]] = {
        (m, p) for m, p in db.execute(select(Draft.method, Draft.path).where(Draft.source_document_id == doc.id)).all()
    }
    fresh: list[ParsedApi] = []
    for parsed in result.apis:
        key = (parsed.content.method, parsed.content.path)
        if key not in seen:
            seen.add(key)
            fresh.append(parsed)

    if doc.system is not None:
        return _drafts_for_system(db, doc, doc.system, fresh, llm)

    systems = {s.name: s for s in db.execute(select(System).order_by(System.id)).scalars()}
    routes, notes = route_systems(llm, list(systems), fresh)
    by_system: dict[str, list[ParsedApi]] = {}
    unassigned: list[ParsedApi] = []
    for i, parsed in enumerate(fresh):
        if i in routes:
            by_system.setdefault(routes[i], []).append(parsed)
        else:
            unassigned.append(parsed)
    for name, apis in by_system.items():
        notes += _drafts_for_system(db, doc, systems[name], apis, llm)
    _unassigned_drafts(db, doc, unassigned)
    return notes


def process_document(factory: sessionmaker[Session], storage: DocumentStorage, llm: Llm, document_id: int) -> None:
    with factory() as db:
        doc = db.get(SourceDocument, document_id)
        if doc is None:
            return
        try:
            result = parse_document(llm, storage.read(doc.storage_key), PurePath(doc.filename).suffix.lower())
            if not result.apis and not result.errors:
                raise DocumentFormatError("文档中没有找到任何 API")
            notes = create_drafts(db, doc, result, llm)
            doc.item_errors = result.errors + notes
            if result.apis:
                doc.status, doc.error = DocumentStatus.completed, None
                create_hints(db, doc, result)
            else:
                doc.status, doc.error = DocumentStatus.failed, "所有条目都无法解析"
            doc.processed_at = datetime.now()
            db.commit()
        except Exception as e:
            db.rollback()
            if not isinstance(e, DocumentFormatError):
                log.exception("整理源文档 %s 失败", document_id)
            doc = db.get(SourceDocument, document_id)
            if doc is not None:
                doc.status = DocumentStatus.failed
                doc.error = str(e) if isinstance(e, DocumentFormatError) else f"整理时出错：{e}"
                doc.processed_at = datetime.now()
                db.commit()
