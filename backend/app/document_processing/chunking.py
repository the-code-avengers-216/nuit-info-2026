"""Section-aware chunking for retrieval (RAG)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .structure import parse_sections


@dataclass
class Chunk:
    id: str
    document_id: str
    section: str
    text: str
    start: int
    end: int


def chunk_markdown(document_id: str, markdown: str, *, target: int = 800, overlap: int = 120) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section in parse_sections(markdown):
        body_start = section["body_start"] if section["level"] else section["start"]
        body = markdown[body_start : section["end"]]
        # Paragraph spans inside the section body.
        spans = [(m.start() + body_start, m.end() + body_start) for m in re.finditer(r"\S(?:.|\n(?!\n))*", body)]
        current_start, current_end = None, None
        for start, end in spans:
            if current_start is None:
                current_start, current_end = start, end
            elif end - current_start <= target:
                current_end = end
            else:
                chunks.append(_make(document_id, len(chunks), section["title"], markdown, current_start, current_end))
                current_start = max(current_start, current_end - overlap)
                # Snap overlap start to a word boundary.
                while current_start < start and not markdown[current_start - 1].isspace():
                    current_start += 1
                current_end = end
            # Very long single paragraph: hard split.
            while current_end - current_start > target * 1.6:
                cut = markdown.rfind(" ", current_start + 1, current_start + target)
                if cut <= current_start + overlap:
                    cut = current_start + target
                chunks.append(_make(document_id, len(chunks), section["title"], markdown, current_start, cut))
                current_start = max(current_start, cut - overlap)
        if current_start is not None:
            chunks.append(_make(document_id, len(chunks), section["title"], markdown, current_start, current_end))
    return chunks


def _make(doc_id: str, n: int, section: str, text: str, start: int, end: int) -> Chunk:
    return Chunk(id=f"{doc_id}#{n}", document_id=doc_id, section=section, text=text[start:end].strip(), start=start, end=end)
