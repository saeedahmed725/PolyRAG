"""Typed quality report contract for the ingestion layer.

The quality stage is a read-only sidecar: cleaned documents keep the four-key
metadata contract ``{source, file_name, file_type, title}`` and the report is
carried next to them (CLI JSON today, API/worker persistence later).

``QualityChecks`` separates descriptive flags from problem checks:

- Descriptive (always ``bool``, never warnings, no score impact):
  ``mixed_language``, ``mixed_direction_content`` (any prose line mixing Arabic
  and Latin scripts), ``tables_detected``.
- Problems (also exposed in ``QualityReport.warnings`` as stable
  :class:`WarningCode` values): ``empty_content``, ``arabic_text_valid``,
  ``possible_rtl_reversal``, ``suspected_text_order_corruption``,
  ``corrupted_characters``, ``pages_failed``, ``ocr_required``.
- ``pages_failed`` and ``ocr_required`` are ``None`` when the check does not
  apply (non-PDF sources and PDFs without page statistics): ``None`` means "not
  evaluated", not "passed".
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final, Self

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, model_validator

SCORE_VERSION: Final[str] = "2"
# A PDF page with fewer extracted characters than this is considered failed
# (empty page or a page where text extraction produced almost nothing).
PAGE_MIN_CHARS: Final[int] = 20


class QualityStatus(StrEnum):
    """Overall usability of the extracted content."""

    PASS = "pass"
    WARNING = "warning"
    FAIL = "fail"


class WarningCode(StrEnum):
    """Stable machine-readable quality findings.

    Only actual problems are warning codes. Descriptive flags such as
    ``mixed_language`` or ``tables_detected`` live in ``QualityChecks`` only.
    """

    EMPTY_CONTENT = "empty_content"
    OCR_REQUIRED = "ocr_required"
    PAGES_FAILED = "pages_failed"
    CORRUPTED_CHARACTERS = "corrupted_characters"
    ARABIC_TEXT_INVALID = "arabic_text_invalid"
    POSSIBLE_RTL_EXTRACTION_ISSUE = "possible_rtl_extraction_issue"
    SUSPECTED_TEXT_ORDER_CORRUPTION = "suspected_text_order_corruption"


class PageStats(BaseModel):
    """Per-page extracted character counts reported by the parser (PDF)."""

    model_config = ConfigDict(frozen=True)

    pages_total: int = Field(ge=0)
    per_page_chars: tuple[NonNegativeInt, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if len(self.per_page_chars) != self.pages_total:
            raise ValueError("per_page_chars must contain exactly one count per page")
        return self

    @property
    def pages_failed(self) -> int:
        """Number of pages with fewer than :data:`PAGE_MIN_CHARS` characters."""
        return sum(1 for chars in self.per_page_chars if chars < PAGE_MIN_CHARS)

    @property
    def all_pages_failed(self) -> bool:
        """True when the document has pages and none of them produced usable text."""
        return self.pages_total > 0 and self.pages_failed == self.pages_total


class QualityChecks(BaseModel):
    """Outcomes of the deterministic quality checks (descriptive + problem)."""

    model_config = ConfigDict(frozen=True)

    empty_content: bool
    arabic_text_valid: bool
    possible_rtl_reversal: bool
    suspected_text_order_corruption: bool
    corrupted_characters: bool
    mixed_language: bool
    mixed_direction_content: bool
    tables_detected: bool
    pages_failed: bool | None
    ocr_required: bool | None


class QualityMetrics(BaseModel):
    """Supporting numbers behind the checks (not part of the gate decision)."""

    model_config = ConfigDict(frozen=True)

    char_count: int
    word_count: int
    arabic_ratio: float
    latin_ratio: float
    corrupted_chars: int
    presentation_form_chars: int
    rtl_suspect_lines: int
    mixed_script_lines: int
    text_order_suspect_lines: int
    pages_total: int | None
    pages_failed: int | None


class QualityReport(BaseModel):
    """Structured quality assessment returned next to the cleaned documents."""

    model_config = ConfigDict(frozen=True)

    status: QualityStatus
    quality_score: float
    language: tuple[str, ...]
    checks: QualityChecks
    metrics: QualityMetrics
    warnings: tuple[WarningCode, ...]
    score_version: str = SCORE_VERSION
