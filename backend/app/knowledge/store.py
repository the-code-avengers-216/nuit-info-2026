"""Loads, validates and queries the knowledge base.

Integrity rules enforced at load time (a broken record is rejected, never silently fixed):
  * schema validation (see schema.KBEvent), unique ids, dates within 2006–2046;
  * a record may only be a `documented_fact` if it starts on or before KB_FACT_CUTOFF —
    anything later must be scheduled / announced / forecast / scenario / hypothetical.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.text import strip_accents

from .schema import KBEvent, Status

log = logging.getLogger(__name__)
DATA_DIR = Path(__file__).parent / "data"


@dataclass
class LoadReport:
    loaded: int = 0
    rejected: list[dict[str, str]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


class KnowledgeBase:
    def __init__(self, events: list[KBEvent], report: LoadReport | None = None):
        self.events = sorted(events, key=lambda e: (e.start_date, e.id))
        self.by_id = {e.id: e for e in self.events}
        self.report = report or LoadReport(loaded=len(events))

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, *, fact_cutoff: date, dirs: list[Path] | None = None) -> "KnowledgeBase":
        dirs = dirs or [DATA_DIR]
        report = LoadReport()
        events: dict[str, KBEvent] = {}
        for directory in dirs:
            if not directory or not directory.exists():
                continue
            for path in sorted(directory.glob("*.json")):
                report.files.append(path.name)
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    report.rejected.append({"id": path.name, "reason": f"invalid JSON: {exc}"})
                    continue
                for item in raw if isinstance(raw, list) else raw.get("events", []):
                    event, reason = cls._validate(item, fact_cutoff)
                    if event is None:
                        report.rejected.append({"id": str(item.get("id", "?")), "reason": reason})
                    elif event.id in events:
                        report.rejected.append({"id": event.id, "reason": f"duplicate id (also in another record)"})
                    else:
                        events[event.id] = event
        report.loaded = len(events)
        if report.rejected:
            log.warning("Knowledge base: %d records rejected", len(report.rejected))
        log.info("Knowledge base: %d records loaded from %d files", report.loaded, len(report.files))
        return cls(list(events.values()), report)

    @staticmethod
    def _validate(item: dict[str, Any], fact_cutoff: date) -> tuple[KBEvent | None, str]:
        try:
            event = KBEvent.model_validate(item)
        except ValidationError as exc:
            return None, "; ".join(e["msg"] for e in exc.errors())[:300]
        if event.status == Status.documented_fact and event.start_date > fact_cutoff:
            return None, f"documented_fact dated after the fact cutoff {fact_cutoff.isoformat()}"
        if event.status == Status.documented_fact and event.end_date and event.end_date > fact_cutoff:
            return None, "documented_fact whose end date is after the fact cutoff"
        return event, ""

    # ------------------------------------------------------------------ query
    def filter(
        self,
        *,
        q: str | None = None,
        categories: list[str] | None = None,
        statuses: list[str] | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        scope: str | None = None,
    ) -> list[KBEvent]:
        out = self.events
        if categories:
            out = [e for e in out if e.category.value in categories]
        if statuses:
            out = [e for e in out if e.status.value in statuses]
        if year_from is not None:
            out = [e for e in out if (e.end_date or e.start_date).year >= year_from]
        if year_to is not None:
            out = [e for e in out if e.start_date.year <= year_to]
        if scope:
            s = strip_accents(scope.lower())
            out = [e for e in out if s in strip_accents(e.scope.lower())]
        if q:
            terms = [strip_accents(t) for t in q.lower().split() if t]
            out = [e for e in out if all(t in strip_accents(e.search_text().lower()) for t in terms)]
        return out

    def stats(self) -> dict[str, Any]:
        return {
            "total": len(self.events),
            "by_category": dict(Counter(e.category.value for e in self.events)),
            "by_status": dict(Counter(e.status.value for e in self.events)),
            "by_year": dict(sorted(Counter(e.year for e in self.events).items())),
            "rejected": len(self.report.rejected),
            "files": self.report.files,
            "year_min": self.events[0].year if self.events else None,
            "year_max": self.events[-1].year if self.events else None,
        }


    # ------------------------------------------------------------------ user imports
    def add(self, events: list[KBEvent]) -> None:
        self.events = sorted([*self.events, *events], key=lambda e: (e.start_date, e.id))
        self.by_id = {e.id: e for e in self.events}
        self.report.loaded = len(self.events)

    def next_user_id(self, year: int, taken: set[str] | None = None) -> str:
        """Imported records use the EVT-YYYY-9NNN range, apart from the curated ones."""
        taken = set(self.by_id) | (taken or set())
        n = 9001
        while f"EVT-{year}-{n}" in taken:
            n += 1
        return f"EVT-{year}-{n}"


def user_events_path() -> Path:
    from app.core.config import get_settings

    return get_settings().data_dir / "kb_user" / "user_events.json"


def save_user_events(kb: KnowledgeBase) -> None:
    path = user_events_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    items = [e.model_dump(mode="json") for e in kb.events if e.origin == "user_import"]
    path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


_kb: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        from app.core.config import get_settings

        settings = get_settings()
        dirs = [DATA_DIR] + ([settings.kb_extra_dir] if settings.kb_extra_dir else []) + [user_events_path().parent]
        _kb = KnowledgeBase.load(fact_cutoff=settings.kb_fact_cutoff, dirs=dirs)
    return _kb
