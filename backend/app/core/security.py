"""Upload validation: extension whitelist, magic bytes, size limits, zip-bomb guard, safe filenames."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

ALLOWED_KINDS = {"pdf", "docx", "txt", "md"}
_EXT_TO_KIND = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".markdown": "md"}


class UploadRejected(ValueError):
    """Raised with a user-facing message when an upload is refused."""


@dataclass
class ValidatedUpload:
    filename: str
    kind: str
    data: bytes


def safe_filename(name: str, max_len: int = 120) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if ch.isprintable())
    name = re.sub(r"[<>:\"|?*]", "_", name).strip(" .")
    if len(name) > max_len:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: max_len - len(ext) - 1] + "." + ext) if dot else name[:max_len]
    return name or "document"


def kind_from_filename(name: str) -> str:
    lower = name.lower()
    for ext, kind in _EXT_TO_KIND.items():
        if lower.endswith(ext):
            return kind
    raise UploadRejected("Unsupported file type. Allowed: PDF, DOCX, TXT, Markdown.")


def validate_upload(filename: str, data: bytes, *, max_bytes: int, max_docx_uncompressed: int) -> ValidatedUpload:
    filename = safe_filename(filename)
    kind = kind_from_filename(filename)
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > max_bytes:
        raise UploadRejected(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")

    if kind == "pdf":
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise UploadRejected("This file does not look like a valid PDF.")
    elif kind == "docx":
        if not data.startswith(b"PK\x03\x04"):
            raise UploadRejected("This file does not look like a valid DOCX document.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
                if "word/document.xml" not in names:
                    raise UploadRejected("This archive is not a Word document.")
                total = sum(info.file_size for info in zf.infolist())
                if total > max_docx_uncompressed:
                    raise UploadRejected("The document expands to an unsafe size and was rejected.")
        except zipfile.BadZipFile as exc:
            raise UploadRejected("The DOCX file is corrupted.") from exc
    else:  # txt / md
        if b"\x00" in data[:8192]:
            raise UploadRejected("Binary content is not allowed in a text file.")
        decode_text(data)  # raises if undecodable
    return ValidatedUpload(filename=filename, kind=kind, data=data)


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UploadRejected("Could not decode the text file (use UTF-8).")
