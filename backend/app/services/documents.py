"""Document ingestion: validate -> extract -> analyse structure -> index for retrieval.

Only the extracted text is stored (with an expiry); the original file bytes are discarded after extraction.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import UploadRejected
from app.core.text import detect_language
from app.database.db import session_scope
from app.database.models import Document, DocumentVersion, iso, utcnow
from app.document_processing.chunking import chunk_markdown
from app.document_processing.entities import extract_entities
from app.document_processing.extractors import extract_markdown
from app.document_processing.injection import scan_for_injection
from app.document_processing.structure import compute_stats, parse_sections
from app.knowledge.store import get_kb

from .changes import add_version, current_version
from .rag import get_index

log = logging.getLogger(__name__)


def _expiry():
    hours = get_settings().document_retention_hours
    return utcnow() + timedelta(hours=hours) if hours > 0 else None


def create_document(db: Session, *, filename: str, kind: str, size: int, origin: str = "upload") -> Document:
    doc = Document(filename=filename, title=filename.rsplit(".", 1)[0], kind=kind, size_bytes=size, origin=origin,
                   status="processing", expires_at=_expiry())
    db.add(doc)
    db.flush()
    return doc


def analyse_content(doc: Document, content: str) -> None:
    sections = parse_sections(content)
    doc.structure = sections
    doc.stats = compute_stats(content, sections)
    doc.entities = extract_entities(content)
    doc.injection_flags = scan_for_injection(content)
    doc.language = detect_language(content[:4000])
    first_heading = next((s["title"] for s in sections if s["level"] == 1), None)
    if first_heading and doc.origin != "generated":
        doc.title = first_heading[:300]


def index_document(doc_id: str, content: str) -> int:
    index = get_index()
    index.remove_where("docs", "document_id", doc_id)
    chunks = chunk_markdown(doc_id, content)
    index.add("docs", [(c.id, c.text, {"document_id": doc_id, "section": c.section, "start": c.start, "end": c.end})
                       for c in chunks])
    return len(chunks)


def process_upload(doc_id: str, kind: str, data: bytes) -> None:
    """Runs in a background task. Never logs document content."""
    settings = get_settings()
    try:
        content = extract_markdown(kind, data, max_pdf_pages=settings.max_pdf_pages)
    except UploadRejected as exc:
        _fail(doc_id, str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - corrupted files must not crash the worker
        log.warning("Extraction failed for document %s: %s", doc_id, type(exc).__name__)
        _fail(doc_id, "The document could not be read (corrupted or unsupported content).")
        return
    finally:
        del data
    finalize_document(doc_id, content, source="original", note="Extracted from upload")


def finalize_document(doc_id: str, content: str, *, source: str, note: str) -> None:
    with session_scope() as db:
        doc = db.get(Document, doc_id)
        if doc is None:
            return
        analyse_content(doc, content)
        add_version(db, doc, content, source, note)
        doc.status = "ready"
        doc.error = None
    try:
        n = index_document(doc_id, content)
        log.info("Document %s ready (%d chunks indexed)", doc_id, n)
    except Exception as exc:  # noqa: BLE001
        log.warning("Indexing failed for %s: %s", doc_id, exc)


def _fail(doc_id: str, message: str) -> None:
    with session_scope() as db:
        doc = db.get(Document, doc_id)
        if doc:
            doc.status = "failed"
            doc.error = message


def refresh_after_new_version(db: Session, doc: Document) -> None:
    """Re-run deterministic analysis and re-index after a version change (apply/manual edit/restore)."""
    content = current_version(db, doc).content
    analyse_content(doc, content)
    try:
        index_document(doc.id, content)
    except Exception as exc:  # noqa: BLE001
        log.warning("Re-indexing failed for %s: %s", doc.id, exc)


def serialize_document(db: Session, doc: Document, *, with_content: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": doc.id, "filename": doc.filename, "title": doc.title, "kind": doc.kind, "origin": doc.origin,
        "size_bytes": doc.size_bytes, "status": doc.status, "error": doc.error, "language": doc.language,
        "stats": doc.stats or {}, "injection_flags": doc.injection_flags or [],
        "created_at": iso(doc.created_at), "updated_at": iso(doc.updated_at),
        "expires_at": iso(doc.expires_at),
        "current_version_id": doc.current_version_id, "version_count": len(doc.versions),
    }
    if with_content:
        version = current_version(db, doc) if doc.versions else None
        data.update({
            "structure": doc.structure or [], "entities": doc.entities or {},
            "content": version.content if version else "",
            "current_version": _version_dict(version) if version else None,
            "versions": [_version_dict(v) for v in doc.versions],
        })
    return data


def _version_dict(v: DocumentVersion) -> dict[str, Any]:
    return {"id": v.id, "version_no": v.version_no, "source": v.source, "note": v.note,
            "created_at": iso(v.created_at), "length": len(v.content)}


def reindex_all() -> None:
    """Startup: index the knowledge base and every ready document (the vector store is in-memory)."""
    index = get_index()
    kb = get_kb()
    index.add("kb", [(e.id, e.search_text(), {"category": e.category.value, "status": e.status.value, "year": e.year})
                     for e in kb.events])
    with session_scope() as db:
        docs = db.scalars(select(Document).where(Document.status == "ready")).all()
        for doc in docs:
            if doc.versions:
                index_document(doc.id, current_version(db, doc).content)


def purge_expired() -> int:
    """Delete documents past their retention date (privacy by default)."""
    with session_scope() as db:
        expired = db.scalars(select(Document).where(Document.expires_at.is_not(None), Document.expires_at < utcnow())).all()
        for doc in expired:
            get_index().remove_where("docs", "document_id", doc.id)
            db.delete(doc)
        if expired:
            log.info("Retention: purged %d expired documents", len(expired))
        return len(expired)
