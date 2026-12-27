"""Application settings for the PolyRAG backend.

Ingestion and chunking defaults are overridable via ``POLYRAG_*`` environment
variables. Chunking defaults keep the measured values validated in
``evaluation/reports/chunking_token_budget_validation_report.md`` and
``evaluation/reports/chunking_structure_validation_report.md``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.helpers import ALLOWED_EXTENSIONS, EXTENSION_TO_TYPE
from app.ingestion.chunking.tokens import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DOC_MAX_LEN,
    SPECIAL_OVERHEAD,
)

DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MiB


class Settings(BaseSettings):
    """Runtime settings, overridable via ``POLYRAG_*`` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="POLYRAG_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Local files and URL downloads share the same default byte cap.
    max_file_bytes: int = Field(default=DEFAULT_MAX_BYTES, gt=0)
    url_max_bytes: int = Field(default=DEFAULT_MAX_BYTES, gt=0)

    # URL fetching guardrails.
    url_timeout_seconds: float = Field(default=30.0, gt=0)
    url_max_redirects: int = Field(default=5, ge=0)
    url_allow_private: bool = False  # tests / trusted internal networks only

    # Docling: OCR stays off for now (scanned PDFs are rejected with NeedsOCR).
    docling_ocr_enabled: bool = False

    # Structure-aware chunking / embedding token budget. The defaults are the
    # measured BGE-M3 values from the chunking validation experiments.
    chunk_size: int = Field(default=CHUNK_SIZE, gt=0)
    chunk_overlap: int = Field(default=CHUNK_OVERLAP, ge=0)
    doc_max_len: int = Field(default=DOC_MAX_LEN, gt=0)
    special_overhead: int = Field(default=SPECIAL_OVERHEAD, ge=0)

    # Extensions accepted by the ingestion layer.
    allowed_extensions: tuple[str, ...] = ALLOWED_EXTENSIONS

    # Infrastructure services.
    database_url: str = "postgresql+psycopg://polyrag:polyrag@localhost:5432/polyrag"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection: str = "polyrag_chunks"

    # BGE-M3 embedding inference (conservative defaults for 4 GiB VRAM).
    embedding_device: Literal["auto", "cpu", "cuda"] = "auto"
    embedding_use_fp16: bool = True
    embedding_batch_size: int = Field(default=8, gt=0)
    embedding_service_url: str | None = None
    embedding_service_timeout: float = Field(default=300.0, gt=0)

    # Hybrid retrieval (raw weighted fusion baseline).
    hybrid_alpha: float = Field(default=0.5, ge=0.0, le=1.0)
    dense_top_k: int = Field(default=30, gt=0)
    sparse_top_k: int = Field(default=30, gt=0)
    retrieval_top_k: int = Field(default=10, gt=0)

    # Optional cross-encoder reranker (disabled by default for 4 GiB VRAM).
    reranker_enabled: bool = False
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_top_n: int = Field(default=20, gt=0)

    # LLM configuration (provider-independent via langchain init_chat_model).
    llm_model: str = "openai:gpt-4o-mini"
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    title_llm_model: str | None = None

    # Optional Langfuse tracing & evaluation (disabled by default).
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"

    # Auth, storage, CORS, and rate limiting (API layer).
    jwt_secret: str = "dev-insecure-change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_minutes: int = Field(default=30, gt=0)
    jwt_refresh_token_days: int = Field(default=7, gt=0)
    upload_dir: str = "data/uploads"
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    rate_limit_enabled: bool = True
    rate_limit_chat_per_minute: int = Field(default=30, gt=0)
    rate_limit_upload_per_minute: int = Field(default=20, gt=0)

    @model_validator(mode="after")
    def _validate_chunking(self) -> Settings:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be in [0, chunk_size)")
        if self.special_overhead >= self.doc_max_len:
            raise ValueError("special_overhead must be in [0, doc_max_len)")
        return self

    @field_validator("allowed_extensions")
    @classmethod
    def _validate_allowed_extensions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized: list[str] = []
        for extension in value:
            candidate = extension.strip().lower()
            if candidate not in EXTENSION_TO_TYPE:
                raise ValueError(
                    f"unsupported extension {extension!r}; "
                    f"supported: {', '.join(ALLOWED_EXTENSIONS)}"
                )
            normalized.append(candidate)
        return tuple(dict.fromkeys(normalized))


def get_settings() -> Settings:
    """Return fresh settings (cheap; env is read on each call)."""
    return Settings()
