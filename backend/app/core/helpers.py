"""Shared lookups and small helpers reused across PolyRAG backend modules.

This module is the single source of truth for:
- the supported ingestion file types and their extension/MIME mappings;
- small path and URL helpers used by config, the parser registry, the URL
  guards, and the ingestion pipeline;
- :class:`FenceTracker`, the CommonMark fenced-code tracker shared by markdown
  cleaning and the structure-aware chunker.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Final, Literal, cast, get_args
from urllib.parse import unquote, urlsplit

FileType = Literal["pdf", "docx", "pptx", "xlsx", "html", "md", "csv", "epub", "latex"]

SUPPORTED_FILE_TYPES: Final[tuple[FileType, ...]] = cast(tuple[FileType, ...], get_args(FileType))

# Canonical extension used when a URL download is written to a temp file so
# Docling picks the right backend.
TYPE_TO_EXTENSION: Final[dict[FileType, str]] = {
    "pdf": ".pdf",
    "docx": ".docx",
    "pptx": ".pptx",
    "xlsx": ".xlsx",
    "html": ".html",
    "md": ".md",
    "csv": ".csv",
    "epub": ".epub",
    "latex": ".tex",
}

# Extensions that map to a supported type but are not its canonical extension.
_EXTENSION_ALIASES: Final[dict[str, FileType]] = {".htm": "html"}

# Extension -> file type. Old binary Office formats (.doc/.xls/.ppt), .txt,
# .json, code, RTF ... are intentionally not mapped and get rejected.
EXTENSION_TO_TYPE: Final[dict[str, FileType]] = {
    **{extension: file_type for file_type, extension in TYPE_TO_EXTENSION.items()},
    **_EXTENSION_ALIASES,
}

MIME_TO_TYPE: Final[dict[str, FileType]] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/html": "html",
    "application/xhtml+xml": "html",
    "text/markdown": "md",
    "text/x-markdown": "md",
    "text/csv": "csv",
    "application/csv": "csv",
    "application/epub+zip": "epub",
    "application/x-latex": "latex",
    "application/x-tex": "latex",
    "text/x-latex": "latex",
    "text/x-tex": "latex",
}

# Extensions accepted by default (canonical extensions followed by aliases).
ALLOWED_EXTENSIONS: Final[tuple[str, ...]] = tuple(EXTENSION_TO_TYPE)

DEFAULT_DOWNLOAD_NAME: Final[str] = "download"

_MAX_FILE_NAME_LENGTH: Final[int] = 255

_FENCE_RE: Final[re.Pattern[str]] = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")


class FenceTracker:
    """Track fenced code blocks using CommonMark opening/closing rules."""

    def __init__(self) -> None:
        self._char: str | None = None
        self._length = 0

    @property
    def in_fence(self) -> bool:
        return self._char is not None

    def feed(self, line: str) -> bool:
        """Update state for ``line``; return True when it is a fence delimiter."""
        match = _FENCE_RE.match(line)
        if match is None:
            return False
        run, info = match.group(2), match.group(3)
        char = run[0]
        if self._char is None:
            if char == "`" and "`" in info:
                return False
            self._char, self._length = char, len(run)
            return True
        if char == self._char and len(run) >= self._length and not info.strip():
            self._char, self._length = None, 0
            return True
        return False


def normalize_suffix(name_or_path: str | Path) -> str:
    """Return the lower-cased suffix of a file name/path (empty when absent)."""
    return Path(name_or_path).suffix.lower()


def file_type_from_name(name_or_path: str | Path) -> FileType | None:
    """Map a file name or path to a supported file type using its extension."""
    return EXTENSION_TO_TYPE.get(normalize_suffix(name_or_path))


def file_type_from_mime(content_type: str | None) -> FileType | None:
    """Map a Content-Type value (parameters ignored) to a supported file type."""
    if not content_type:
        return None
    mime = content_type.split(";", 1)[0].strip().lower()
    return MIME_TO_TYPE.get(mime)


def allowed_file_types(allowed_extensions: Iterable[str] | None) -> frozenset[FileType] | None:
    """Resolve allowed extensions to the supported file types they refer to.

    ``None`` means no restriction (every supported type is allowed).
    """
    if allowed_extensions is None:
        return None
    file_types: set[FileType] = set()
    for extension in allowed_extensions:
        file_type = file_type_from_name(f"file{extension.strip().lower()}")
        if file_type is not None:
            file_types.add(file_type)
    return frozenset(file_types)


def canonical_extension(file_type: FileType) -> str:
    """Return the canonical extension (with dot) for a supported file type."""
    return TYPE_TO_EXTENSION[file_type]


def is_http_url(value: str) -> bool:
    """Return True when ``value`` starts with ``http://`` or ``https://``."""
    return value.strip().lower().startswith(("http://", "https://"))


def file_name_from_url(url: str) -> str:
    """Return a safe last URL path segment, or ``download`` when there is none.

    Percent-decoding happens before taking the last segment so encoded slashes
    or ``..`` sequences cannot smuggle path separators into metadata names.
    """
    decoded = unquote(urlsplit(url).path).replace("\\", "/")
    name = "".join(ch for ch in Path(decoded).name if ch.isprintable()).strip().rstrip(". ")
    if len(name) > _MAX_FILE_NAME_LENGTH:
        suffix = Path(name).suffix
        if len(suffix) > 16:
            suffix = ""
        name = name[: _MAX_FILE_NAME_LENGTH - len(suffix)] + suffix
    if name in {"", ".", ".."}:
        return DEFAULT_DOWNLOAD_NAME
    return name
