"""Turn uploaded files into normalised Markdown (headings, paragraphs, lists) while keeping structure.

The original bytes are processed from a temporary file that is deleted immediately afterwards.
"""
from __future__ import annotations

import io
import os
import re
import statistics
import tempfile
from collections import Counter

from app.core.security import UploadRejected, decode_text


def extract_markdown(kind: str, data: bytes, *, max_pdf_pages: int = 300) -> str:
    if kind == "pdf":
        text = _extract_pdf(data, max_pdf_pages)
    elif kind == "docx":
        text = _extract_docx(data)
    elif kind == "md":
        text = decode_text(data)
    else:
        text = _txt_to_markdown(decode_text(data))
    text = _normalise(text)
    if not text.strip():
        raise UploadRejected("No text could be extracted (scanned PDFs without OCR are not supported yet).")
    return text


def _normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


# ----------------------------------------------------------------------------- PDF
def _extract_pdf(data: bytes, max_pages: int) -> str:
    import pymupdf as fitz  # PyMuPDF

    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        with fitz.open(path) as pdf:
            if pdf.needs_pass:
                raise UploadRejected("Password-protected PDFs are not supported.")
            if pdf.page_count > max_pages:
                raise UploadRejected(f"The PDF has more than {max_pages} pages.")
            lines: list[tuple[float, bool, str]] = []  # (font size, bold, text) ; size 0 = paragraph break
            for page in pdf:
                for block in page.get_text("dict").get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                        if not spans:
                            continue
                        text = "".join(s["text"] for s in spans).strip()
                        size = max(s.get("size", 0) for s in spans)
                        bold = all("bold" in s.get("font", "").lower() or (s.get("flags", 0) & 16) for s in spans)
                        lines.append((round(size, 1), bold, text))
                    lines.append((0, False, ""))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return _pdf_lines_to_markdown(lines)


def _pdf_lines_to_markdown(lines: list[tuple[float, bool, str]]) -> str:
    sizes = [size for size, _, text in lines if size and text]
    if not sizes:
        return ""
    body = Counter(sizes).most_common(1)[0][0]
    heading_sizes = sorted({s for s in sizes if s >= body * 1.15}, reverse=True)[:3]
    out: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            out.append(" ".join(paragraph))
            paragraph.clear()

    for size, bold, text in lines:
        if not text:
            flush()
            continue
        is_heading = len(text) < 120 and not text.endswith((".", ",", ";")) and (
            size in heading_sizes or (bold and size >= body and len(text) < 80)
        )
        if is_heading:
            flush()
            level = heading_sizes.index(size) + 1 if size in heading_sizes else min(len(heading_sizes) + 1, 3)
            out.append("#" * level + " " + text)
        elif re.match(r"^[•\-–▪●◦]\s*", text):
            flush()
            out.append("- " + re.sub(r"^[•\-–▪●◦]\s*", "", text))
        else:
            if paragraph and paragraph[-1].endswith("-") and not paragraph[-1].endswith(" -"):
                paragraph[-1] = paragraph[-1][:-1] + text  # de-hyphenate line breaks
            else:
                paragraph.append(text)
    flush()
    return "\n\n".join(out)


# ---------------------------------------------------------------------------- DOCX
def _extract_docx(data: bytes) -> str:
    import docx  # python-docx
    from docx.oxml.ns import qn

    document = docx.Document(io.BytesIO(data))
    out: list[str] = []
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            from docx.text.paragraph import Paragraph

            para = Paragraph(child, document)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            level = _heading_level(style)
            if level:
                out.append("#" * level + " " + text)
            elif "list" in style.lower() or "liste" in style.lower():
                out.append("- " + text)
            else:
                out.append(text)
        elif child.tag == qn("w:tbl"):
            from docx.table import Table

            table = Table(child, document)
            rows = []
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                rows.append("| " + " | ".join(cells) + " |")
            if rows:
                header_sep = "| " + " | ".join("---" for _ in table.rows[0].cells) + " |"
                out.append("\n".join([rows[0], header_sep, *rows[1:]]))
    return "\n\n".join(out)


def _heading_level(style: str) -> int:
    s = style.lower()
    if s in ("title", "titre"):
        return 1
    m = re.match(r"(heading|titre)\s*(\d)", s)
    if m:
        return min(int(m.group(2)) + (0 if int(m.group(2)) == 1 else 0), 4)
    return 0


# ----------------------------------------------------------------------------- TXT
_NUMBERED_HEADING = re.compile(r"^(\d+(\.\d+)*[.)]?|[IVX]+[.)])\s+\S.{0,80}$")


def _txt_to_markdown(text: str) -> str:
    """Promote obvious heading lines in plain text (numbered titles, short ALL-CAPS lines)."""
    lines = text.replace("\r\n", "\n").split("\n")
    out = []
    skip_next = False
    for i, line in enumerate(lines):
        if skip_next:
            skip_next = False
            continue
        stripped = line.strip()
        prev_blank = i == 0 or not lines[i - 1].strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        # Setext-style underline ("Title" followed by ==== or ----): heading, underline dropped.
        if stripped and len(stripped) < 120 and len(nxt) >= 3 and set(nxt) <= {"="} | {"-"} and len(set(nxt)) == 1:
            title = stripped.lstrip("#").strip()
            letters = [c for c in title if c.isalpha()]
            if letters and all(c.isupper() for c in letters):
                title = title.capitalize()
            first = not any(o.strip() for o in out)
            out.append(("# " if nxt[0] == "=" and first else "## " if nxt[0] == "=" else "### ") + title)
            skip_next = True
            continue
        if stripped and prev_blank and len(stripped) < 90 and not stripped.endswith((".", ",", ";", ":")):
            if _NUMBERED_HEADING.match(stripped):
                depth = stripped.split()[0].count(".")
                out.append("#" * min(2 + max(depth - 1, 0), 4) + " " + stripped)
                continue
            letters = [c for c in stripped if c.isalpha()]
            if len(letters) >= 4 and all(c.isupper() for c in letters):
                out.append("## " + stripped.title())
                continue
        out.append(line)
    return "\n".join(out)


def median_or(values: list[float], default: float) -> float:
    return statistics.median(values) if values else default
