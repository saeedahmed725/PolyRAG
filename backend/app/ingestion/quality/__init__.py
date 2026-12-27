"""Ingestion quality validation: typed report, deterministic checks, gate."""

from __future__ import annotations

from app.ingestion.quality.report import (
    PAGE_MIN_CHARS,
    SCORE_VERSION,
    PageStats,
    QualityChecks,
    QualityMetrics,
    QualityReport,
    QualityStatus,
    WarningCode,
)
from app.ingestion.quality.validator import (
    QualityError,
    QualityPolicy,
    assess_quality,
    detect_language,
    detect_languages,
    enforce_quality,
)

__all__ = [
    "PAGE_MIN_CHARS",
    "SCORE_VERSION",
    "PageStats",
    "QualityChecks",
    "QualityError",
    "QualityMetrics",
    "QualityPolicy",
    "QualityReport",
    "QualityStatus",
    "WarningCode",
    "assess_quality",
    "detect_language",
    "detect_languages",
    "enforce_quality",
]
