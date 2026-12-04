"""Knowledge-base browsing (filters, search, stats)."""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.documents import _read_limited
from app.core.config import get_settings
from app.core.security import UploadRejected, validate_upload
from app.document_processing.extractors import extract_markdown
from app.knowledge.store import get_kb
from app.llm.factory import get_provider
from app.services import kb_import
from app.services.rag import get_index

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


def _event(e) -> dict:  # noqa: ANN001
    return {**e.model_dump(mode="json"), "is_fact": e.is_fact, "year": e.year}


@router.get("/events")
def events(
    q: str | None = None,
    category: list[str] | None = Query(default=None),
    status: list[str] | None = Query(default=None),
    year_from: int | None = None,
    year_to: int | None = None,
    scope: str | None = None,
    semantic: bool = False,
    limit: int = 60,
    offset: int = 0,
) -> dict:
    kb = get_kb()
    if q and semantic:
        hits = get_index().search("kb", q, k=80)
        allowed = {e.id for e in kb.filter(categories=category, statuses=status, year_from=year_from, year_to=year_to,
                                           scope=scope)}
        items = [kb.by_id[h.id] for h in hits if h.id in allowed]
    else:
        items = kb.filter(q=q, categories=category, statuses=status, year_from=year_from, year_to=year_to, scope=scope)
    limit = max(1, min(limit, 200))
    return {"total": len(items), "items": [_event(e) for e in items[offset : offset + limit]]}


@router.get("/events/{event_id}")
def event(event_id: str) -> dict:
    e = get_kb().by_id.get(event_id)
    if not e:
        raise HTTPException(404, "Record not found")
    return _event(e)


@router.get("/stats")
def stats() -> dict:
    kb = get_kb()
    return {**kb.stats(), "rejected_records": kb.report.rejected[:50]}


# ------------------------------------------------------------------ enrich the base from a document
@router.post("/import")
async def import_document(file: UploadFile = File(...)) -> dict:
    """Extract the dated achievements (2006–2046) of a document and check them. Nothing is saved here."""
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        data = await _read_limited(file, max_bytes)
        upload = validate_upload(file.filename or "document", data, max_bytes=max_bytes,
                                 max_docx_uncompressed=settings.max_docx_uncompressed_mb * 1024 * 1024)
        text = extract_markdown(upload.kind, upload.data, max_pdf_pages=settings.max_pdf_pages)
    except UploadRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - unreadable file
        raise HTTPException(status_code=422, detail="The document could not be read.") from exc
    finally:
        await file.close()
    if not text.strip():
        raise HTTPException(status_code=422, detail="No text found in the document.")
    return await kb_import.propose(upload.filename, text, get_provider())


class AcceptIn(BaseModel):
    document: str = Field(min_length=1, max_length=200)
    items: list[kb_import.AcceptedItem] = Field(max_length=50)


@router.post("/import/accept")
def accept_import(body: AcceptIn) -> dict:
    """Save the proposals a person accepted (validated again with the knowledge-base rules)."""
    return kb_import.accept(body.document, body.items)
