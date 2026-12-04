"""Export a document version (Markdown) to DOCX (python-docx), PDF (ReportLab), Markdown or plain text."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)")


@dataclass
class Block:
    kind: str  # heading|paragraph|bullet|numbered|table|rule
    text: str = ""
    level: int = 0
    rows: list[list[str]] | None = None


def parse_markdown(md: str) -> list[Block]:
    blocks: list[Block] = []
    paragraph: list[str] = []
    table: list[list[str]] = []

    def flush_para() -> None:
        if paragraph:
            blocks.append(Block("paragraph", " ".join(s.strip() for s in paragraph)))
            paragraph.clear()

    def flush_table() -> None:
        if table:
            blocks.append(Block("table", rows=[r for r in table if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]))
            table.clear()

    for line in md.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            flush_para()
            table.append([c.strip() for c in stripped.strip("|").split("|")])
            continue
        flush_table()
        if not stripped:
            flush_para()
        elif m := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush_para()
            blocks.append(Block("heading", m.group(2).strip(), level=len(m.group(1))))
        elif m := re.match(r"^[-*•]\s+(.*)$", stripped):
            flush_para()
            blocks.append(Block("bullet", m.group(1)))
        elif m := re.match(r"^\d+[.)]\s+(.*)$", stripped):
            flush_para()
            blocks.append(Block("numbered", m.group(1)))
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            flush_para()
            blocks.append(Block("rule"))
        elif stripped.startswith("<!--"):
            continue
        else:
            paragraph.append(stripped)
    flush_para()
    flush_table()
    return blocks


def _runs(text: str) -> list[tuple[str, str]]:
    """Split inline markdown into (style, text) runs: style in {'', 'b', 'i', 'code'}."""
    out = []
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            out.append(("b", part[2:-2]))
        elif part.startswith("`") and part.endswith("`"):
            out.append(("code", part[1:-1]))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append(("i", part[1:-1]))
        else:
            out.append(("", part))
    return out


def to_plain_text(md: str) -> str:
    lines = []
    for b in parse_markdown(md):
        text = "".join(t for _, t in _runs(b.text))
        if b.kind == "heading":
            lines += ["", text.upper() if b.level == 1 else text, "=" * len(text) if b.level <= 2 else ""]
        elif b.kind == "bullet":
            lines.append(f"  • {text}")
        elif b.kind == "numbered":
            lines.append(f"  - {text}")
        elif b.kind == "table":
            lines += ["  " + " | ".join(r) for r in b.rows or []]
        elif b.kind == "rule":
            lines.append("-" * 40)
        else:
            lines += [text, ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def to_docx(md: str, title: str, footer_note: str = "") -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    document = docx.Document()
    styles = document.styles
    styles["Normal"].font.name = "Calibri"
    styles["Normal"].font.size = Pt(11)
    document.core_properties.title = title
    document.core_properties.author = "DocAgent"
    for b in parse_markdown(md):
        if b.kind == "heading":
            document.add_heading("".join(t for _, t in _runs(b.text)), level=min(b.level, 4))
            continue
        if b.kind == "table" and b.rows:
            cols = max(len(r) for r in b.rows)
            table = document.add_table(rows=len(b.rows), cols=cols)
            table.style = "Table Grid"
            for i, row in enumerate(b.rows):
                for j, cell in enumerate(row):
                    table.cell(i, j).text = cell
                    if i == 0:
                        for run in table.cell(i, j).paragraphs[0].runs:
                            run.bold = True
            continue
        if b.kind == "rule":
            document.add_paragraph("—" * 20).alignment = WD_ALIGN_PARAGRAPH.CENTER
            continue
        style = {"bullet": "List Bullet", "numbered": "List Number"}.get(b.kind)
        para = document.add_paragraph(style=style)
        for kind, text in _runs(b.text):
            run = para.add_run(text)
            run.bold = kind == "b"
            run.italic = kind == "i"
            if kind == "code":
                run.font.name = "Consolas"
    if footer_note:
        section = document.sections[0]
        footer = section.footer.paragraphs[0]
        footer.text = footer_note
        for run in footer.runs:
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def to_pdf(md: str, title: str, footer_note: str = "") -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ink = colors.HexColor("#121826")
    accent = colors.HexColor("#C2410C")
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=10.5, leading=15, textColor=ink,
                          alignment=TA_LEFT, spaceAfter=6)
    h = {
        1: ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceBefore=6, spaceAfter=12),
        2: ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=14, leading=19, spaceBefore=12, spaceAfter=6,
                          textColor=accent),
        3: ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=12, leading=16, spaceBefore=8, spaceAfter=4),
    }

    def inline(text: str) -> str:
        html = []
        for kind, t in _runs(text):
            t = escape(t)
            html.append({"b": f"<b>{t}</b>", "i": f"<i>{t}</i>", "code": f'<font face="Courier">{t}</font>'}.get(kind, t))
        return "".join(html)

    story: list = []
    pending_list: list = []
    list_kind = None

    def flush_list() -> None:
        nonlocal list_kind
        if pending_list:
            story.append(ListFlowable(
                [ListItem(Paragraph(inline(t), body), leftIndent=12) for t in pending_list],
                bulletType="bullet" if list_kind == "bullet" else "1", start=None if list_kind == "bullet" else 1,
                leftIndent=14, bulletFontSize=8,
            ))
            pending_list.clear()
        list_kind = None

    for b in parse_markdown(md):
        if b.kind in ("bullet", "numbered"):
            if list_kind and list_kind != b.kind:
                flush_list()
            list_kind = b.kind
            pending_list.append(b.text)
            continue
        flush_list()
        if b.kind == "heading":
            story.append(Paragraph(inline(b.text), h[min(b.level, 3)]))
        elif b.kind == "table" and b.rows:
            data = [[Paragraph(inline(c), body) for c in row] for row in b.rows]
            table = Table(data, repeatRows=1)
            table.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1EDE4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story += [table, Spacer(1, 8)]
        elif b.kind == "rule":
            story.append(HRFlowable(width="100%", color=colors.HexColor("#CBD5E1")))
        else:
            story.append(Paragraph(inline(b.text), body))
    flush_list()

    def decorate(canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(2 * cm, 1.2 * cm, footer_note[:150])
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"{doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm, topMargin=2 * cm,
                            bottomMargin=2 * cm, title=title, author="DocAgent")
    doc.build(story or [Paragraph("(empty document)", body)], onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()


EXPORT_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
}


def export_document(md: str, title: str, fmt: str, footer_note: str = "") -> bytes:
    if fmt == "docx":
        return to_docx(md, title, footer_note)
    if fmt == "pdf":
        return to_pdf(md, title, footer_note)
    if fmt == "md":
        return md.encode("utf-8")
    if fmt == "txt":
        return to_plain_text(md).encode("utf-8")
    raise ValueError("Unsupported export format")
