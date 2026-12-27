"""Deterministic ingestion quality assessment and quality gate.

``assess_quality`` is a pure, model-free heuristic pass over cleaned documents.
It never rewrites text; it reports structured checks, metrics and stable warning
codes. ``enforce_quality`` turns a report into a gate decision and raises
:class:`QualityError` when the configured policy rejects the document.

Descriptive checks (``mixed_language``, ``mixed_direction_content``,
``tables_detected``) are factual flags and never produce warnings. Warning
codes are reserved for actual problems: in particular
``suspected_text_order_corruption`` requires bidi-disorder signals on a mixed
script line (e.g. ``":Mixed"`` or ``"it. inside"``), not merely Arabic and
Latin text sharing a line.

Scoring (``score_version = "2"``): start at ``1.0`` and subtract a fixed
penalty per triggered warning code, clamped to ``[0.0, 1.0]``. The score is a
documented heuristic for triage, not a statistically calibrated probability of
extraction accuracy.

Gate policy:
- ``default``: block only ``fail`` reports (warnings pass).
- ``strict``: block ``fail`` reports and any ``warning``; descriptive flags
  never block because they are not warning codes.
- ``force``: never block; the report is still returned and recorded.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from enum import StrEnum
from functools import lru_cache
from typing import Final

from langchain_core.documents import Document

from app.core.helpers import FileType
from app.ingestion.parsers.errors import IngestionError
from app.ingestion.quality.report import (
    SCORE_VERSION,
    PageStats,
    QualityChecks,
    QualityMetrics,
    QualityReport,
    QualityStatus,
    WarningCode,
)

# Language detection works on scripts: "ar" = Arabic script, "en" = Latin script.
_MIN_LANGUAGE_LETTERS: Final[int] = 2
_MIN_LANGUAGE_RATIO: Final[float] = 0.10

# Corrupted characters: U+FFFD, control chars (except newline/tab), private-use.
_CORRUPTED_RATIO_THRESHOLD: Final[float] = 0.01
_CORRUPTED_MIN_COUNT: Final[int] = 5

# A line is a reversal suspect when it starts with terminal punctuation (e.g.
# ".صنلا" instead of "النص.") and does not end with it. See ``_analyze_lines``.
_RTL_SUSPECT_RATIO_THRESHOLD: Final[float] = 0.30
_RTL_MIN_LINE_LETTERS: Final[int] = 3
_TERMINAL_PUNCTUATION: Final[frozenset[str]] = frozenset(".!؟?،؛:")

_PENALTIES: Final[dict[WarningCode, float]] = {
    WarningCode.EMPTY_CONTENT: 1.0,
    WarningCode.OCR_REQUIRED: 0.8,
    WarningCode.ARABIC_TEXT_INVALID: 0.25,
    WarningCode.POSSIBLE_RTL_EXTRACTION_ISSUE: 0.25,
    WarningCode.CORRUPTED_CHARACTERS: 0.25,
    WarningCode.PAGES_FAILED: 0.15,
    WarningCode.SUSPECTED_TEXT_ORDER_CORRUPTION: 0.15,
}

_FENCE_LINE_RE: Final[re.Pattern[str]] = re.compile(r"^\s*(`{3,}|~{3,})")
_TABLE_SEPARATOR_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$"
)
# Mixed-direction disorder signals on a line that has both Arabic and Latin
# scripts (the mere coexistence of both scripts is descriptive only):
# - terminal punctuation directly before a Latin word (e.g. " :Mixed", which is
#   a reversed "Mixed:");
# - sentence punctuation inside a Latin token followed by a lowercase word
#   (e.g. "it. inside", a sentence-final fragment moved to the start).
_SUSPICIOUS_LATIN_PUNCT_RE: Final[re.Pattern[str]] = re.compile(r"(?:^|\s)[.,;:!?][A-Za-z]")
_SUSPICIOUS_SENTENCE_SPLIT_RE: Final[re.Pattern[str]] = re.compile(
    r"\b[A-Za-z]{2,}[.!?]\s+[a-z]{2,}"
)
_MD_LINK_TARGET_RE: Final[re.Pattern[str]] = re.compile(r"\]\([^)]*\)")
_BARE_URL_RE: Final[re.Pattern[str]] = re.compile(r"(?:https?://|www\.)\S+")


@lru_cache(maxsize=4096)
def _script_of_letter(char: str) -> str | None:
    """Return ``"ar"``/``"en"`` for Arabic/Latin letters, else ``None``."""
    if not unicodedata.category(char).startswith("L"):
        return None
    name = unicodedata.name(char, "")
    if "ARABIC" in name:
        return "ar"
    if "LATIN" in name:
        return "en"
    return None


def _is_presentation_form(char: str) -> bool:
    code = ord(char)
    return 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF


def _is_corrupted_char(char: str) -> bool:
    if char == "\ufffd":
        return True
    if char in "\n\r\t":
        return False
    return unicodedata.category(char) in {"Cc", "Co", "Cs"}


def _analyze_lines(text: str) -> tuple[int, int, int, int]:
    """Return ``(eligible, reversal_suspect, mixed_script, text_order_suspect)``.

    All counts are over prose lines outside fenced code blocks; Markdown table
    rows are skipped here (tables are reported by ``tables_detected``) so they
    do not dilute the prose-line ratios.

    - ``mixed_script``: lines containing both Arabic and Latin letters.
    - ``text_order_suspect``: mixed-script lines with bidi-disorder signals
      (reversed punctuation before a Latin word or a split Latin sentence).
    """
    eligible = 0
    suspect = 0
    mixed_script = 0
    text_order_suspect = 0
    in_fence = False
    for raw_line in text.split("\n"):
        if _FENCE_LINE_RE.match(raw_line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = raw_line.strip()
        if not line or line.startswith("|"):
            continue
        if sum(1 for ch in line if ch.isalpha()) < _RTL_MIN_LINE_LETTERS:
            continue
        eligible += 1

        if (
            line[0] in _TERMINAL_PUNCTUATION
            and len(line) > 1
            and line[1] not in _TERMINAL_PUNCTUATION
            and line[-1] not in _TERMINAL_PUNCTUATION
        ):
            suspect += 1

        # Link targets carry long Latin URLs; only visible text matters here.
        visible = _BARE_URL_RE.sub(" ", _MD_LINK_TARGET_RE.sub("]", line))
        has_arabic = any(_script_of_letter(ch) == "ar" for ch in visible)
        has_latin = any(_script_of_letter(ch) == "en" for ch in visible)
        if not (has_arabic and has_latin):
            continue
        mixed_script += 1
        if (
            _SUSPICIOUS_LATIN_PUNCT_RE.search(visible) is not None
            or _SUSPICIOUS_SENTENCE_SPLIT_RE.search(visible) is not None
        ):
            text_order_suspect += 1
    return eligible, suspect, mixed_script, text_order_suspect


def _detect_table(text: str) -> bool:
    """Return True when ``text`` contains a Markdown pipe-table separator row."""
    in_fence = False
    for raw_line in text.split("\n"):
        if _FENCE_LINE_RE.match(raw_line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if _TABLE_SEPARATOR_RE.match(raw_line) is not None:
            return True
    return False


def _letter_counts(text: str) -> dict[str, int]:
    """Count Arabic and Latin letters in ``text``."""
    counts: dict[str, int] = {"ar": 0, "en": 0}
    for char in text:
        script = _script_of_letter(char)
        if script is not None:
            counts[script] += 1
    return counts


def _languages_from_counts(counts: dict[str, int]) -> tuple[str, ...]:
    total_letters = counts["ar"] + counts["en"]
    return tuple(
        code
        for code in ("ar", "en")
        if total_letters
        and counts[code] >= _MIN_LANGUAGE_LETTERS
        and counts[code] / total_letters >= _MIN_LANGUAGE_RATIO
    )


def detect_languages(text: str) -> tuple[str, ...]:
    """Return detected script languages (``ar`` / ``en``) in a stable order."""
    return _languages_from_counts(_letter_counts(text))


def detect_language(text: str) -> str:
    """Return the dominant script language of ``text``.

    Returns ``"ar"`` or ``"en"`` for Arabic/Latin script text, the dominant
    script for mixed text, and ``"unknown"`` when no language reaches the
    quality-detection thresholds.
    """
    counts = _letter_counts(text)
    languages = _languages_from_counts(counts)
    if not languages:
        return "unknown"
    if len(languages) == 1:
        return languages[0]
    return "ar" if counts["ar"] >= counts["en"] else "en"


def assess_quality(
    documents: Sequence[Document],
    *,
    file_type: FileType,
    page_stats: PageStats | None = None,
    ocr_enabled: bool = False,
) -> QualityReport:
    """Assess extracted documents and return a deterministic :class:`QualityReport`.

    ``page_stats`` is only used for PDFs; for other sources the page-related
    checks and metrics are ``None`` (not evaluated). ``ocr_enabled`` controls
    whether a PDF whose pages all failed is reported as ``ocr_required`` (OCR
    disabled) or ``pages_failed`` (OCR already tried); both cases fail the
    gate.
    """
    text = "\n\n".join(doc.page_content for doc in documents)

    counts: dict[str, int] = {"ar": 0, "en": 0}
    corrupted = 0
    presentation = 0
    for char in text:
        script = _script_of_letter(char)
        if script is not None:
            counts[script] += 1
        if _is_presentation_form(char):
            presentation += 1
        if _is_corrupted_char(char):
            corrupted += 1

    total_letters = counts["ar"] + counts["en"]
    arabic_ratio = round(counts["ar"] / total_letters, 4) if total_letters else 0.0
    latin_ratio = round(counts["en"] / total_letters, 4) if total_letters else 0.0
    language = _languages_from_counts(counts)

    empty_content = not text.strip()
    corrupted_ratio = corrupted / len(text) if text else 0.0
    corrupted_flag = corrupted > 0 and (
        corrupted_ratio >= _CORRUPTED_RATIO_THRESHOLD or corrupted >= _CORRUPTED_MIN_COUNT
    )
    arabic_text_valid = presentation == 0

    eligible, suspect_lines, mixed_script_lines, text_order_suspect_lines = _analyze_lines(text)
    possible_rtl_reversal = (
        suspect_lines >= 1 and suspect_lines / max(1, eligible) >= _RTL_SUSPECT_RATIO_THRESHOLD
    )
    mixed_language = "ar" in language and "en" in language
    mixed_direction_content = mixed_script_lines >= 1
    suspected_text_order_corruption = text_order_suspect_lines >= 1
    tables_detected = _detect_table(text)

    pdf_stats = page_stats if file_type == "pdf" and page_stats is not None else None
    pages_failed_count = pdf_stats.pages_failed if pdf_stats is not None else None
    pages_failed: bool | None = pages_failed_count > 0 if pages_failed_count is not None else None
    all_pages_failed = pdf_stats is not None and pdf_stats.all_pages_failed
    ocr_required: bool | None = (
        (all_pages_failed and not ocr_enabled) if pdf_stats is not None else None
    )

    found: set[WarningCode] = set()
    if empty_content:
        found.add(WarningCode.EMPTY_CONTENT)
    if ocr_required:
        found.add(WarningCode.OCR_REQUIRED)
    if pages_failed:
        found.add(WarningCode.PAGES_FAILED)
    if corrupted_flag:
        found.add(WarningCode.CORRUPTED_CHARACTERS)
    if not arabic_text_valid:
        found.add(WarningCode.ARABIC_TEXT_INVALID)
    if possible_rtl_reversal:
        found.add(WarningCode.POSSIBLE_RTL_EXTRACTION_ISSUE)
    if suspected_text_order_corruption:
        found.add(WarningCode.SUSPECTED_TEXT_ORDER_CORRUPTION)
    warnings = tuple(code for code in WarningCode if code in found)

    blocking = empty_content or bool(ocr_required) or all_pages_failed
    if blocking:
        status = QualityStatus.FAIL
    elif warnings:
        status = QualityStatus.WARNING
    else:
        status = QualityStatus.PASS

    deduction = sum(_PENALTIES[code] for code in warnings)
    quality_score = round(max(0.0, 1.0 - deduction), 2)

    checks = QualityChecks(
        empty_content=empty_content,
        arabic_text_valid=arabic_text_valid,
        possible_rtl_reversal=possible_rtl_reversal,
        suspected_text_order_corruption=suspected_text_order_corruption,
        corrupted_characters=corrupted_flag,
        mixed_language=mixed_language,
        mixed_direction_content=mixed_direction_content,
        tables_detected=tables_detected,
        pages_failed=pages_failed,
        ocr_required=ocr_required,
    )
    metrics = QualityMetrics(
        char_count=len(text),
        word_count=len(text.split()),
        arabic_ratio=arabic_ratio,
        latin_ratio=latin_ratio,
        corrupted_chars=corrupted,
        presentation_form_chars=presentation,
        rtl_suspect_lines=suspect_lines,
        mixed_script_lines=mixed_script_lines,
        text_order_suspect_lines=text_order_suspect_lines,
        pages_total=pdf_stats.pages_total if pdf_stats is not None else None,
        pages_failed=pages_failed_count,
    )
    return QualityReport(
        status=status,
        quality_score=quality_score,
        language=language,
        checks=checks,
        metrics=metrics,
        warnings=warnings,
        score_version=SCORE_VERSION,
    )


class QualityPolicy(StrEnum):
    """How the quality gate reacts to a :class:`QualityReport`."""

    DEFAULT = "default"
    STRICT = "strict"
    FORCE = "force"


class QualityError(IngestionError):
    """The quality gate rejected the extracted content."""

    code = "quality_failed"

    def __init__(self, report: QualityReport) -> None:
        self.report = report
        codes = ", ".join(code.value for code in report.warnings) or report.status.value
        super().__init__(f"extracted content failed the quality gate ({codes})")


def enforce_quality(report: QualityReport, policy: QualityPolicy = QualityPolicy.DEFAULT) -> None:
    """Raise :class:`QualityError` when ``policy`` rejects ``report``."""
    if policy == QualityPolicy.FORCE:
        return
    if policy == QualityPolicy.STRICT and report.status != QualityStatus.PASS:
        raise QualityError(report)
    if report.status == QualityStatus.FAIL:
        raise QualityError(report)
