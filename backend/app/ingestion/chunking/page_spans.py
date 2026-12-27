"""Per-page character spans inside cleaned markdown.

Docling can export each page separately with
``export_to_markdown(image_placeholder="", page_no=n)``. When the normalized
per-page exports joined with ``"\\n\\n"`` reproduce the cleaned document text
exactly, every page maps to a half-open ``[start_index, end_index)`` range.
Otherwise no spans are produced: page metadata is never guessed.

The Docling parser attaches raw per-page exports as a metadata sidecar that the
ingestion pipeline pops before cleaning (like the page stats sidecar), computes
:func:`compute_page_spans`, and exposes the spans on ``IngestionResult``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.ingestion.cleaning.markdown import normalize_markdown

_PAGE_SEPARATOR: Final[str] = "\n\n"


@dataclass(frozen=True)
class PageSpan:
    """Half-open character range ``[start_index, end_index)`` of one page."""

    page_no: int
    start_index: int
    end_index: int


def compute_page_spans(
    text: str, page_texts: Iterable[tuple[int, str]] | None
) -> tuple[PageSpan, ...]:
    """Return page spans when per-page exports reproduce ``text`` exactly.

    ``page_texts`` are raw ``(page_no, markdown)`` exports in page order. Pages
    whose normalized markdown is empty are skipped. An empty tuple is returned
    when the source has no page exports or when the joined pages do not equal
    ``text`` (so page metadata is never guessed).
    """
    normalized = [(page_no, normalize_markdown(raw or "")) for page_no, raw in (page_texts or ())]
    normalized = [(page_no, page) for page_no, page in normalized if page]
    if not normalized:
        return ()
    if _PAGE_SEPARATOR.join(page for _, page in normalized) != text:
        return ()
    spans: list[PageSpan] = []
    cursor = 0
    for page_no, page in normalized:
        spans.append(PageSpan(page_no=page_no, start_index=cursor, end_index=cursor + len(page)))
        cursor += len(page) + len(_PAGE_SEPARATOR)
    return tuple(spans)


def pages_for_range(
    start_index: int, end_index: int, page_spans: Sequence[PageSpan]
) -> tuple[int | None, int | None]:
    """Return ``(page_start, page_end)`` of pages overlapping ``[start, end)``.

    ``page_spans`` are expected in page order. When no page overlaps the range
    (or when ``page_spans`` is empty), ``(None, None)`` is returned.
    """
    overlapping = [
        span.page_no
        for span in page_spans
        if span.start_index < end_index and span.end_index > start_index
    ]
    if not overlapping:
        return None, None
    return overlapping[0], overlapping[-1]
