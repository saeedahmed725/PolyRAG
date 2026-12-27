"""Structure-aware chunking: BGE-M3 token budget, page spans, chunk metadata."""

from __future__ import annotations

from app.ingestion.chunking.blocks import Block, segment_blocks
from app.ingestion.chunking.chunker import (
    HEADERS_TO_SPLIT_ON,
    chunk_document,
    chunk_documents,
)
from app.ingestion.chunking.errors import ChunkingError, MappingError
from app.ingestion.chunking.offsets import split_with_offsets
from app.ingestion.chunking.page_spans import (
    PageSpan,
    compute_page_spans,
    pages_for_range,
)
from app.ingestion.chunking.tables import split_table_block
from app.ingestion.chunking.tokens import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    CONTENT_TOKEN_BUDGET,
    DEFAULT_CHUNKING_CONFIG,
    DOC_MAX_LEN,
    EMBEDDING_VERSION,
    MODEL_ID,
    MODEL_REVISION,
    SPECIAL_OVERHEAD,
    ChunkingConfig,
    TokenCounter,
    count_tokens,
    get_tokenizer,
    make_size_splitter,
)

__all__ = [
    "CHUNK_OVERLAP",
    "CHUNK_SIZE",
    "CONTENT_TOKEN_BUDGET",
    "DEFAULT_CHUNKING_CONFIG",
    "DOC_MAX_LEN",
    "EMBEDDING_VERSION",
    "HEADERS_TO_SPLIT_ON",
    "MODEL_ID",
    "MODEL_REVISION",
    "SPECIAL_OVERHEAD",
    "Block",
    "ChunkingConfig",
    "ChunkingError",
    "MappingError",
    "PageSpan",
    "TokenCounter",
    "chunk_document",
    "chunk_documents",
    "compute_page_spans",
    "count_tokens",
    "get_tokenizer",
    "make_size_splitter",
    "pages_for_range",
    "segment_blocks",
    "split_table_block",
    "split_with_offsets",
]
