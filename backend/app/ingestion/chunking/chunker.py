"""Structure-aware chunking of cleaned markdown documents.

Orchestrates the contract validated in
``evaluation/reports/chunking_structure_validation_report.md``:

- ``MarkdownHeaderTextSplitter`` (h1/h2/h3, headers stripped) splits markdown
  into sections; a section of at most ``config.chunk_size`` tokens becomes one
  chunk as-is (small tables stay intact automatically).
- A longer section is segmented into prose and pipe-table blocks
  (:mod:`app.ingestion.chunking.blocks`); tables are split by
  :func:`app.ingestion.chunking.tables.split_table_block`, prose with the
  token-sized recursive splitter.
- Absolute ``start_index`` / ``end_index`` offsets come from
  :mod:`app.ingestion.chunking.offsets` and drive page spans; they are not
  part of the stored chunk metadata contract.

Chunk metadata follows the PRD (10.2) contract exactly:
``chunk_id, document_id, workspace_id, chunk_index, text, page_start,
page_end, section, language, file_name, embedding_version``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final
from uuid import UUID, uuid4

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter

from app.ingestion.chunking.blocks import segment_blocks
from app.ingestion.chunking.offsets import (
    ChunkPiece,
    LineMap,
    iter_lines,
    map_range,
    map_section_lines,
    split_and_map,
)
from app.ingestion.chunking.page_spans import PageSpan, pages_for_range
from app.ingestion.chunking.tables import split_table_block
from app.ingestion.chunking.tokens import (
    DEFAULT_CHUNKING_CONFIG,
    EMBEDDING_VERSION,
    ChunkingConfig,
    TokenCounter,
    count_tokens,
    make_size_splitter,
)
from app.ingestion.quality.validator import detect_language

HEADERS_TO_SPLIT_ON: Final[list[tuple[str, str]]] = [
    ("#", "h1"),
    ("##", "h2"),
    ("###", "h3"),
]
_HEADER_KEYS: Final[tuple[str, str, str]] = ("h1", "h2", "h3")

_SectionChunk = tuple[str, int, int, list[str]]


def _section_path(section: Document) -> list[str]:
    """Return the h1 -> h2 -> h3 path present in a section's metadata."""
    return [str(section.metadata[key]) for key in _HEADER_KEYS if section.metadata.get(key)]


def _chunk_section(
    section_text: str,
    line_maps: Sequence[LineMap],
    token_counter: TokenCounter,
    config: ChunkingConfig,
) -> list[ChunkPiece]:
    """Return pieces of one section with absolute source offsets."""
    if token_counter(section_text) <= config.chunk_size:
        start, end = map_range(line_maps, 0, len(section_text))
        return [(section_text, start, end)]
    pieces: list[ChunkPiece] = []
    for block in segment_blocks(section_text):
        if block.kind == "table":
            pieces.extend(split_table_block(section_text, block, line_maps, token_counter, config))
        else:
            pieces.extend(
                split_and_map(
                    section_text[block.start : block.end],
                    block.start,
                    line_maps,
                    make_size_splitter(token_counter, config.chunk_size, config.chunk_overlap),
                    token_counter,
                    config.chunk_overlap,
                )
            )
    return pieces


def _optional_id(value: str | UUID | None) -> str | None:
    return None if value is None else str(value)


def _build_chunk(
    document: Document,
    chunk_index: int,
    piece: ChunkPiece,
    section_path: list[str],
    page_spans: Sequence[PageSpan],
    document_id: str | UUID | None,
    workspace_id: str | UUID | None,
) -> Document:
    text, start, end = piece
    page_start, page_end = pages_for_range(start, end, page_spans)
    metadata = {
        "chunk_id": str(uuid4()),
        "document_id": _optional_id(document_id),
        "workspace_id": _optional_id(workspace_id),
        "chunk_index": chunk_index,
        "text": text,
        "page_start": page_start,
        "page_end": page_end,
        "section": " > ".join(section_path) if section_path else None,
        "language": detect_language(text),
        "file_name": document.metadata.get("file_name"),
        "embedding_version": EMBEDDING_VERSION,
    }
    return Document(page_content=text, metadata=metadata)


def chunk_document(
    document: Document,
    *,
    page_spans: Sequence[PageSpan] = (),
    token_counter: TokenCounter = count_tokens,
    config: ChunkingConfig | None = None,
    document_id: str | UUID | None = None,
    workspace_id: str | UUID | None = None,
) -> list[Document]:
    """Split one cleaned markdown document into structure-aware chunks.

    Every chunk is at most ``config.chunk_size`` tokens (by ``token_counter``)
    and carries the PRD chunk metadata contract. Absolute offsets are still
    computed internally to assign ``page_start`` / ``page_end`` (``None`` when
    ``page_spans`` is empty).
    """
    config = config or DEFAULT_CHUNKING_CONFIG
    text = document.page_content
    if not text.strip():
        return []
    orig_lines = list(iter_lines(text))
    markdown_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON, strip_headers=True
    )
    spans = tuple(page_spans)

    section_chunks: list[_SectionChunk] = []
    cursor = 0
    for section in markdown_splitter.split_text(text):
        section_text = section.page_content
        if not section_text:
            continue
        line_maps, cursor = map_section_lines(section_text, orig_lines, cursor)
        section_path = _section_path(section)
        section_chunks.extend(
            (piece_text, start, end, section_path)
            for piece_text, start, end in _chunk_section(
                section_text, line_maps, token_counter, config
            )
        )

    return [
        _build_chunk(
            document,
            index,
            (chunk_text, start, end),
            section_path,
            spans,
            document_id,
            workspace_id,
        )
        for index, (chunk_text, start, end, section_path) in enumerate(section_chunks)
    ]


def chunk_documents(
    documents: Sequence[Document],
    *,
    page_spans: Sequence[PageSpan] = (),
    token_counter: TokenCounter = count_tokens,
    config: ChunkingConfig | None = None,
    document_id: str | UUID | None = None,
    workspace_id: str | UUID | None = None,
) -> list[Document]:
    """Chunk every cleaned document; ``page_spans`` belong to ``documents[0]``.

    ``chunk_index`` starts at 0 for each cleaned document. Page spans are only
    applied to the first document because Docling's per-page exports describe
    the full document markdown.
    """
    spans = tuple(page_spans)
    chunks: list[Document] = []
    for index, document in enumerate(documents):
        chunks.extend(
            chunk_document(
                document,
                page_spans=spans if index == 0 else (),
                token_counter=token_counter,
                config=config,
                document_id=document_id,
                workspace_id=workspace_id,
            )
        )
    return chunks
