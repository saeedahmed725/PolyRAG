"""Deterministic markdown cleaning applied after parsing.

Cleaning is intentionally conservative so headings, lists and tables that
Docling produced stay valid for the Phase 2 markdown header splitter and the
``start_index`` offsets computed on the cleaned text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from langchain_core.documents import Document

from app.core.helpers import FenceTracker, FileType
from app.ingestion.parsers.base import DocumentMetadata

# CommonMark-style ATX heading: optional closing sequence needs whitespace
# before it, so trailing '#' that is part of the title (e.g. "C#") is kept.
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")


def normalize_markdown(text: str) -> str:
    """Normalize line endings, trailing whitespace and blank runs.

    - ``\\r\\n`` / ``\\r`` become ``\\n``.
    - Trailing whitespace is stripped outside fenced code blocks.
    - Runs of blank lines collapse to a single blank line outside fences;
      lines inside fenced code blocks are preserved (except line endings).
    - Leading/trailing blank lines are removed; the output has no final newline.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    fence = FenceTracker()
    blank_pending = False

    for line in text.split("\n"):
        if fence.feed(line):
            if blank_pending and out:
                out.append("")
            blank_pending = False
            out.append(line.rstrip())
            continue
        if fence.in_fence:
            out.append(line)
            continue
        cleaned = line.rstrip()
        if not cleaned:
            blank_pending = True
            continue
        if blank_pending and out:
            out.append("")
        blank_pending = False
        out.append(cleaned)

    while out and out[0] == "":
        out.pop(0)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def extract_title(markdown: str) -> str | None:
    """Return the document title: first ``#`` heading, else first heading.

    Some Docling backends export the document title at a lower heading level
    (e.g. ``##`` for DOCX/LaTeX, as seen in the fixtures), so when no ``#``
    heading exists we fall back to the first heading of any level. Headings
    inside fenced code blocks are ignored.
    """
    first_heading: str | None = None
    fence = FenceTracker()
    for line in markdown.split("\n"):
        if fence.feed(line):
            continue
        if fence.in_fence:
            continue
        match = _HEADING_RE.match(line)
        if match is None:
            continue
        level, title = match.group(1), match.group(2).strip()
        if not title:
            continue
        if len(level) == 1:
            return title
        if first_heading is None:
            first_heading = title
    return first_heading


def clean_documents(
    documents: Iterable[Document],
    *,
    source: str,
    file_name: str,
    file_type: FileType,
    fallback_title: str | None = None,
) -> list[Document]:
    """Normalize each document's markdown and attach the unified metadata contract.

    The title is the first ``#`` heading, else the first heading of any level.
    When the markdown has no heading at all, ``fallback_title`` is used (the
    pipeline passes the HTML ``<title>`` text for HTML sources).
    """
    normalized = [normalize_markdown(doc.page_content or "") for doc in documents]
    normalized = [text for text in normalized if text]

    title: str | None = None
    for text in normalized:
        title = extract_title(text)
        if title is not None:
            break
    if title is None:
        title = fallback_title

    metadata: DocumentMetadata = DocumentMetadata(
        source=source,
        file_name=file_name,
        file_type=file_type,
        title=title,
    )
    return [Document(page_content=text, metadata=dict(metadata)) for text in normalized]
