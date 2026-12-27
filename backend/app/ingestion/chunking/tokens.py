"""BGE-M3 tokenizer access and chunking configuration.

Every default here is validated in the evaluation notebooks before being used
in production (see ``evaluation/reports/chunking_token_budget_validation_report.md``
and ``evaluation/reports/chunking_structure_validation_report.md``):

- the tokenizer is loaded from the pinned Hugging Face revision (local cache
  first so offline workers work, download only as a fallback);
- token counts use ``add_special_tokens=False`` and the length function is
  ``len(tokenizer.encode(text, add_special_tokens=False))``;
- chunks are capped at ``chunk_size`` tokens and the embedding budget
  ``doc_max_len - special_overhead`` leaves room for a section prefix;
- :func:`make_size_splitter` is the single factory for token-sized recursive
  splitters (prose, table fallback, oversized rows).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Final

from langchain_text_splitters import RecursiveCharacterTextSplitter

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase

    from app.core.config import Settings

MODEL_ID: Final[str] = "BAAI/bge-m3"
MODEL_REVISION: Final[str] = "5617a9f61b028005a4858fdac845db406aefb181"
EMBEDDING_VERSION: Final[str] = "bge-m3-v1"

CHUNK_SIZE: Final[int] = 600
CHUNK_OVERLAP: Final[int] = 100
DOC_MAX_LEN: Final[int] = 1024
SPECIAL_OVERHEAD: Final[int] = 2
CONTENT_TOKEN_BUDGET: Final[int] = DOC_MAX_LEN - SPECIAL_OVERHEAD

TokenCounter = Callable[[str], int]


@dataclass(frozen=True)
class ChunkingConfig:
    """Chunking and embedding-budget limits (measured defaults, overridable)."""

    chunk_size: int = CHUNK_SIZE
    chunk_overlap: int = CHUNK_OVERLAP
    doc_max_len: int = DOC_MAX_LEN
    special_overhead: int = SPECIAL_OVERHEAD

    def __post_init__(self) -> None:
        if self.chunk_size <= 0:
            raise ValueError("chunk_size must be greater than 0")
        if self.chunk_overlap < 0 or self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be in [0, chunk_size)")
        if self.doc_max_len <= 0:
            raise ValueError("doc_max_len must be greater than 0")
        if self.special_overhead < 0 or self.special_overhead >= self.doc_max_len:
            raise ValueError("special_overhead must be in [0, doc_max_len)")

    @property
    def content_token_budget(self) -> int:
        """Maximum content tokens that fit the embedding model input limit."""
        return self.doc_max_len - self.special_overhead

    @classmethod
    def from_settings(cls, settings: Settings) -> ChunkingConfig:
        """Build the chunking configuration from application settings."""
        return cls(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            doc_max_len=settings.doc_max_len,
            special_overhead=settings.special_overhead,
        )


DEFAULT_CHUNKING_CONFIG: Final[ChunkingConfig] = ChunkingConfig()


@lru_cache(maxsize=1)
def get_tokenizer() -> PreTrainedTokenizerBase:
    """Load the pinned BGE-M3 tokenizer (local cache first, then download)."""
    from transformers import AutoTokenizer

    try:
        return AutoTokenizer.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION, local_files_only=True
        )
    except OSError:
        return AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION)


def count_tokens(text: str) -> int:
    """Return the BGE-M3 token count of ``text`` without special tokens."""
    if not text:
        return 0
    return len(get_tokenizer().encode(text, add_special_tokens=False))


def make_size_splitter(
    token_counter: TokenCounter,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> RecursiveCharacterTextSplitter:
    """Return a recursive character splitter sized in BGE-M3 tokens."""
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=token_counter,
    )
