"""Knowledge-base browsing (filters, search, stats)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.knowledge.store import get_kb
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
