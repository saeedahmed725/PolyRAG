"""Context formatting and structured citation extraction for RAG."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.retrieval.fusion import FusedResult


@dataclass(frozen=True)
class SourceCitation:
    """Structured citation returned to the UI and persisted in ``messages``."""

    point_id: str
    chunk_id: str | None
    document_id: str | None
    file_name: str | None
    page_start: int | None
    page_end: int | None
    section: str | None
    language: str | None
    retrieval_score: float
    dense_score: float
    sparse_score: float
    rerank_score: float | None
    excerpt: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _format_pages(page_start: int | None, page_end: int | None) -> str:
    if page_start is None:
        return ""
    if page_end is None or page_end == page_start:
        return f"p. {page_start}"
    return f"pp. {page_start}-{page_end}"


def build_citations(
    results: Sequence[FusedResult],
    *,
    max_excerpt_chars: int = 400,
) -> list[SourceCitation]:
    """Convert fused retrieval hits into serializable :class:`SourceCitation` objects."""
    citations: list[SourceCitation] = []
    for item in results:
        payload = item.payload
        text = str(payload.get("text", "")).strip()
        excerpt = text[:max_excerpt_chars] + ("..." if len(text) > max_excerpt_chars else "")
        score = item.rerank_score if item.rerank_score is not None else item.hybrid_score
        citations.append(
            SourceCitation(
                point_id=item.point_id,
                chunk_id=payload.get("chunk_id") or item.point_id,
                document_id=payload.get("document_id"),
                file_name=payload.get("file_name"),
                page_start=payload.get("page_start"),
                page_end=payload.get("page_end"),
                section=payload.get("section"),
                language=payload.get("language"),
                retrieval_score=round(float(score), 4),
                dense_score=round(float(item.dense_score), 4),
                sparse_score=round(float(item.sparse_score), 4),
                rerank_score=(
                    round(float(item.rerank_score), 4) if item.rerank_score is not None else None
                ),
                excerpt=excerpt,
                text=text,
            )
        )
    return citations


def format_context_for_llm(results: Sequence[FusedResult]) -> str:
    """Format retrieved chunks as numbered source blocks for the Deep Agent."""
    if not results:
        return "No relevant passages were found in the selected documents."
    blocks: list[str] = []
    for idx, item in enumerate(results, start=1):
        payload = item.payload
        file_name = payload.get("file_name") or "unknown"
        pages = _format_pages(payload.get("page_start"), payload.get("page_end"))
        section = payload.get("section")
        header_parts = [f"[Source {idx}] {file_name}"]
        if pages:
            header_parts.append(f"({pages})")
        if section:
            header_parts.append(f"| Section: {section}")
        text = str(payload.get("text", "")).strip()
        blocks.append(" ".join(header_parts) + f"\n{text}")
    return "\n\n".join(blocks)
