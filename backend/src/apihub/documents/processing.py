"""源文档整理：解析源文档，生成草稿。在后台执行。"""

import logging
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from apihub.catalog.service import find_by_identity
from apihub.curation.grouping import CurationItem, curate
from apihub.documents.storage import DocumentStorage
from apihub.llm.client import Llm
from apihub.models import DocumentStatus, Draft, DraftKind, DraftStatus, SourceDocument
from apihub.parsing.structured import DocumentFormatError, ParseResult, parse_structured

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


def create_drafts(db: Session, doc: SourceDocument, result: ParseResult, llm: Llm) -> list[str]:
    """为解析结果生成草稿，返回要记在源文档上的提示。

    同一源文档里已有相同身份的草稿时跳过（重新整理时去重）。大模型已配置时由 AI 分组和补全。
    """
    system = doc.system
    if system is None:
        raise DocumentFormatError("源文档没有指定系统")
    groups = {g.name: g for g in system.groups}
    seen: set[tuple[str, str]] = {
        (m, p)
        for m, p in db.execute(
            select(Draft.method, Draft.path).where(Draft.source_document_id == doc.id, Draft.system_id == system.id)
        ).all()
    }
    items: list[CurationItem] = []
    for parsed in result.apis:
        c = parsed.content
        if (c.method, c.path) in seen:
            continue
        seen.add((c.method, c.path))
        matched = parsed.group_hint if parsed.group_hint in groups else None
        items.append(CurationItem(content=c, group_hint=parsed.group_hint, group_name=matched))

    notes = curate(llm, system.name, list(groups), items)

    for item in items:
        c = item.content
        # 同一个 API 出现新草稿时，更早的待审草稿被取代
        db.execute(
            update(Draft)
            .where(
                Draft.system_id == system.id,
                Draft.method == c.method,
                Draft.path == c.path,
                Draft.status == DraftStatus.pending,
            )
            .values(status=DraftStatus.superseded)
        )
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


def process_document(factory: sessionmaker[Session], storage: DocumentStorage, llm: Llm, document_id: int) -> None:
    with factory() as db:
        doc = db.get(SourceDocument, document_id)
        if doc is None:
            return
        try:
            result = parse_structured(storage.read(doc.storage_key))
            if not result.apis and not result.errors:
                raise DocumentFormatError("文档中没有找到任何 API")
            notes = create_drafts(db, doc, result, llm)
            doc.item_errors = result.errors + notes
            if result.apis:
                doc.status, doc.error = DocumentStatus.completed, None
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
