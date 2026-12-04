"""Section tree and statistics from normalised Markdown."""
from __future__ import annotations

import re
from typing import Any

from app.core.text import WORD_RE

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)


def parse_sections(markdown: str) -> list[dict[str, Any]]:
    """Return flat list of sections with char offsets (body excludes the heading line)."""
    headings = list(HEADING_RE.finditer(markdown))
    sections: list[dict[str, Any]] = []
    if not headings or headings[0].start() > 0 and markdown[: headings[0].start()].strip():
        end = headings[0].start() if headings else len(markdown)
        body = markdown[:end]
        sections.append(_section("s0", 0, "(Preamble)", 0, 0, end, body))
    for i, h in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(markdown)
        body = markdown[h.end() : end]
        sections.append(_section(f"s{i + 1}", len(h.group(1)), h.group(2).strip(), h.start(), h.end(), end, body))
    return sections


def _section(sid: str, level: int, title: str, start: int, body_start: int, end: int, body: str) -> dict[str, Any]:
    words = len(WORD_RE.findall(body))
    return {"id": sid, "level": level, "title": title, "start": start, "body_start": body_start, "end": end,
            "word_count": words}


def compute_stats(markdown: str, sections: list[dict[str, Any]]) -> dict[str, Any]:
    words = len(WORD_RE.findall(markdown))
    paragraphs = len([p for p in re.split(r"\n{2,}", markdown) if p.strip() and not p.lstrip().startswith("#")])
    return {
        "words": words,
        "characters": len(markdown),
        "paragraphs": paragraphs,
        "sections": len([s for s in sections if s["level"] > 0]),
        "reading_minutes": max(1, round(words / 230)),
    }
