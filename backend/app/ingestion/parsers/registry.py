"""Detect supported input types and resolve their parser.

Phase 1 supports exactly: PDF, DOCX, PPTX, XLSX, HTML, MD, CSV, EPUB, LaTeX
(+ URL pointing to one of these). Every supported type is handled by the same
Docling-backed parser; the registry exists so more parsers can be added later
without changing the pipeline.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from app.core.config import Settings
from app.core.helpers import (
    ALLOWED_EXTENSIONS,
    SUPPORTED_FILE_TYPES,
    FileType,
    allowed_file_types,
    file_type_from_mime,
    file_type_from_name,
    normalize_suffix,
)
from app.ingestion.parsers.base import Parser
from app.ingestion.parsers.errors import UnsupportedInputType

_HTML_SNIFF_RE = re.compile(r"^<(?:!doctype\s+html|html(?:\s|>))", re.IGNORECASE)
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_EPUB_MIMETYPE: Final[bytes] = b"application/epub+zip"
_MIMETYPE_READ_LIMIT: Final[int] = len(_EPUB_MIMETYPE) + 16
_MAX_ZIP_ENTRIES: Final[int] = 10_000

# Directory prefixes that identify each ZIP-based Office container.
_OFFICE_ZIP_PREFIXES: tuple[tuple[str, FileType], ...] = (
    ("word/", "docx"),
    ("ppt/", "pptx"),
    ("xl/", "xlsx"),
)


def _ensure_allowed(file_type: FileType, allowed_extensions: Iterable[str] | None) -> None:
    allowed_types = allowed_file_types(allowed_extensions)
    if allowed_types is not None and file_type not in allowed_types:
        raise UnsupportedInputType(f"file type {file_type!r} is not allowed")


def _sniff_zip(data: bytes) -> FileType | None:
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                return None
            names = {info.filename for info in infos}
            if "mimetype" in names:
                try:
                    # Bounded read: never decompress an untrusted entry in full.
                    with archive.open("mimetype") as entry:
                        if entry.read(_MIMETYPE_READ_LIMIT).strip() == _EPUB_MIMETYPE:
                            return "epub"
                except (KeyError, zipfile.BadZipFile, RuntimeError, OSError):
                    pass
            for prefix, file_type in _OFFICE_ZIP_PREFIXES:
                if any(name.startswith(prefix) for name in names):
                    return file_type
    except zipfile.BadZipFile:
        return None
    return None


def detect_file_type_for_local(
    path: Path, allowed_extensions: Iterable[str] | None = None
) -> FileType:
    """Detect type from a local file's extension (strict allow-list)."""
    file_type = file_type_from_name(path)
    if file_type is None:
        suffix = normalize_suffix(path)
        raise UnsupportedInputType(
            f"unsupported file extension {suffix or '(none)'}; "
            f"supported: {', '.join(ALLOWED_EXTENSIONS)}"
        )
    _ensure_allowed(file_type, allowed_extensions)
    return file_type


def sniff_file_type(data: bytes) -> FileType | None:
    """Best-effort content sniffing for binary formats and HTML.

    Only returns a type when the content is unambiguous; plain text formats
    (md/csv/latex) rely on URL extension or Content-Type instead.
    """
    if not data:
        return None
    head = data[:4096]
    if head.lstrip()[:5] == b"%PDF-":
        return "pdf"
    if head[:4] in _ZIP_SIGNATURES:
        zip_type = _sniff_zip(data)
        if zip_type is not None:
            return zip_type
    text = head.decode("utf-8", errors="ignore").lstrip("\ufeff \t\r\n")
    if _HTML_SNIFF_RE.search(text):
        return "html"
    return None


def detect_file_type_for_url(
    url: str,
    content_type: str | None,
    data: bytes,
    allowed_extensions: Iterable[str] | None = None,
) -> FileType:
    """Detect type from sniffed content, then URL extension, then Content-Type."""
    file_type = (
        sniff_file_type(data)
        or file_type_from_name(urlsplit(url).path)
        or file_type_from_mime(content_type)
    )
    if file_type is None:
        raise UnsupportedInputType(
            "could not detect a supported file type from content, URL extension, "
            f"or Content-Type ({content_type!r})"
        )
    _ensure_allowed(file_type, allowed_extensions)
    return file_type


def get_parser(file_type: FileType, settings: Settings | None = None) -> Parser:
    """Return the parser responsible for ``file_type``.

    The Docling parser is imported lazily so detection tests stay free of the
    Docling/torch import cost.
    """
    if file_type not in SUPPORTED_FILE_TYPES:
        raise UnsupportedInputType(f"unsupported file type: {file_type!r}")
    from app.ingestion.parsers.docling_parser import DoclingParser

    return DoclingParser(settings=settings)
