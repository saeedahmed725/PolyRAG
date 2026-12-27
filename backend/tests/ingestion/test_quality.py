from __future__ import annotations

import pytest
from helpers import AR_PARAGRAPH, AR_TITLE
from langchain_core.documents import Document
from pydantic import ValidationError

from app.ingestion.quality import (
    PAGE_MIN_CHARS,
    PageStats,
    QualityError,
    QualityPolicy,
    QualityReport,
    QualityStatus,
    WarningCode,
    assess_quality,
    enforce_quality,
)


def _doc(text: str) -> Document:
    return Document(page_content=text)


def _warning_report() -> QualityReport:
    return assess_quality([_doc(AR_PARAGRAPH[::-1])], file_type="pdf")


def _failing_report() -> QualityReport:
    return assess_quality(
        [_doc(f"{AR_PARAGRAPH} ok")],
        file_type="pdf",
        page_stats=PageStats(pages_total=2, per_page_chars=(0, 5)),
    )


# ---------------------------------------------------------------------------
# Clean content and descriptive flags
# ---------------------------------------------------------------------------
def test_clean_arabic_document_passes() -> None:
    report = assess_quality([_doc(AR_PARAGRAPH)], file_type="md")
    assert report.status is QualityStatus.PASS
    assert report.quality_score == 1.0
    assert report.language == ("ar",)
    assert report.warnings == ()
    assert report.score_version == "2"
    assert report.checks.arabic_text_valid is True
    assert report.checks.possible_rtl_reversal is False
    assert report.checks.suspected_text_order_corruption is False
    assert report.checks.corrupted_characters is False
    assert report.checks.mixed_language is False
    assert report.checks.mixed_direction_content is False
    assert report.checks.tables_detected is False
    assert report.checks.pages_failed is None
    assert report.checks.ocr_required is None
    assert report.metrics.arabic_ratio == 1.0
    assert report.metrics.latin_ratio == 0.0
    assert report.metrics.mixed_script_lines == 0
    assert report.metrics.text_order_suspect_lines == 0
    assert report.metrics.pages_total is None
    assert report.metrics.pages_failed is None


def test_clean_english_document_passes() -> None:
    text = "# Example\n\nEnglish only paragraph with enough words."
    report = assess_quality([_doc(text)], file_type="md")
    assert report.status is QualityStatus.PASS
    assert report.language == ("en",)
    assert report.metrics.arabic_ratio == 0.0
    assert report.metrics.latin_ratio == 1.0
    assert report.checks.arabic_text_valid is True
    assert report.checks.mixed_language is False
    assert report.checks.pages_failed is None
    assert report.checks.ocr_required is None
    assert report.warnings == ()


def test_mixed_scripts_in_separate_paragraphs_is_not_a_warning() -> None:
    text = f"# {AR_TITLE}\n\n{AR_PARAGRAPH}\n\nEnglish paragraph with MARKER."
    report = assess_quality([_doc(text)], file_type="md")
    assert report.status is QualityStatus.PASS
    assert report.quality_score == 1.0
    assert report.language == ("ar", "en")
    assert report.checks.mixed_language is True
    # The heading itself mixes Arabic and "PolyRAG" (descriptive only).
    assert report.checks.mixed_direction_content is True
    assert report.checks.suspected_text_order_corruption is False
    assert report.warnings == ()
    assert report.metrics.mixed_script_lines == 1
    assert report.metrics.text_order_suspect_lines == 0


def test_arabic_technical_text_with_english_terms_is_descriptive_only() -> None:
    text = (
        f"# {AR_TITLE}\n\n"
        "نستخدم Google Play وApp Store لتوزيع التطبيق، وندعم PDF وDOCX وXLSX.\n\n"
        "تدعم المنصة 3 لغات وتعمل عبر HTTPS مع TLS 1.3.\n\n"
        f"{AR_PARAGRAPH}"
    )
    report = assess_quality([_doc(text)], file_type="md")

    assert report.status is QualityStatus.PASS
    assert report.quality_score == 1.0
    assert report.language == ("ar", "en")
    assert report.checks.mixed_language is True
    assert report.checks.mixed_direction_content is True
    assert report.checks.suspected_text_order_corruption is False
    assert report.warnings == ()
    # Heading (Arabic + "PolyRAG") and the two technical lines are mixed-script.
    assert report.metrics.mixed_script_lines == 3
    assert report.metrics.text_order_suspect_lines == 0

    # Healthy mixed technical text must not be rejected by the strict gate.
    enforce_quality(report, QualityPolicy.STRICT)


# ---------------------------------------------------------------------------
# Arabic validity, corruption and direction heuristics
# ---------------------------------------------------------------------------
def test_presentation_forms_invalidate_arabic_text() -> None:
    text = f"{AR_PARAGRAPH} \ufe8d\ufedf\ufee0\ufeea \ufedf\ufee4"
    report = assess_quality([_doc(text)], file_type="md")
    assert report.checks.arabic_text_valid is False
    assert report.metrics.presentation_form_chars == 6
    assert report.warnings == (WarningCode.ARABIC_TEXT_INVALID,)
    assert report.status is QualityStatus.WARNING
    assert report.quality_score == 0.75


def test_corrupted_characters_flag_when_ratio_or_count_is_high() -> None:
    heavy = "valid text " + ("\x07\ue000\ufffd" * 5)
    report = assess_quality([_doc(heavy)], file_type="md")
    assert report.checks.corrupted_characters is True
    assert report.metrics.corrupted_chars == 15
    assert WarningCode.CORRUPTED_CHARACTERS in report.warnings
    assert report.status is QualityStatus.WARNING

    short = "hello \ufffd"
    assert assess_quality([_doc(short)], file_type="md").checks.corrupted_characters is True

    # One replacement char in a long document stays below the noise threshold.
    noisy = "a" * 1000 + "\ufffd"
    report = assess_quality([_doc(noisy)], file_type="md")
    assert report.checks.corrupted_characters is False
    assert report.metrics.corrupted_chars == 1


def test_rtl_reversal_heuristic_flags_reversed_arabic() -> None:
    reversed_sample = f"## {AR_TITLE[::-1]}\n\n{AR_PARAGRAPH[::-1]}"
    report = assess_quality([_doc(reversed_sample)], file_type="pdf")
    assert report.checks.possible_rtl_reversal is True
    assert report.checks.arabic_text_valid is True
    assert report.warnings == (WarningCode.POSSIBLE_RTL_EXTRACTION_ISSUE,)
    assert report.metrics.rtl_suspect_lines == 1
    assert report.status is QualityStatus.WARNING
    assert report.quality_score == 0.75


def test_rtl_reversal_heuristic_does_not_flag_valid_arabic() -> None:
    valid = f"# {AR_TITLE}\n\n{AR_PARAGRAPH}\n\n{AR_PARAGRAPH}"
    report = assess_quality([_doc(valid)], file_type="pdf")
    assert report.checks.possible_rtl_reversal is False
    assert report.metrics.rtl_suspect_lines == 0
    assert report.warnings == ()


def test_punctuation_at_line_start_alone_is_not_enough_for_short_lines_or_ratio() -> None:
    # Short lines (< 3 letters) and a single suspect line among many prose lines
    # do not cross the reversal heuristic threshold.
    short = "1. x"
    report = assess_quality([_doc(short)], file_type="md")
    assert report.metrics.rtl_suspect_lines == 0
    assert report.checks.possible_rtl_reversal is False

    many_valid = "\n\n".join(f"سطر عربي صحيح رقم {index} ينتهي بنقطة." for index in range(1, 10))
    one_odd = f".NET is a framework\n\n{many_valid}"
    report = assess_quality([_doc(one_odd)], file_type="md")
    assert report.metrics.rtl_suspect_lines == 1
    assert report.checks.possible_rtl_reversal is False


@pytest.mark.parametrize(
    "text",
    [
        f"{AR_PARAGRAPH} sentence :Mixed {AR_PARAGRAPH}",
        f"it. inside {AR_PARAGRAPH} English paragraph marker MARKER_MIXED with Arabic word",
    ],
)
def test_text_order_corruption_signals_are_flagged(text: str) -> None:
    report = assess_quality([_doc(text)], file_type="pdf")
    assert report.status is QualityStatus.WARNING
    assert report.warnings == (WarningCode.SUSPECTED_TEXT_ORDER_CORRUPTION,)
    assert report.checks.suspected_text_order_corruption is True
    assert report.checks.mixed_direction_content is True
    assert report.checks.mixed_language is True
    assert report.metrics.mixed_script_lines == 1
    assert report.metrics.text_order_suspect_lines == 1
    assert report.quality_score == 0.85

    with pytest.raises(QualityError):
        enforce_quality(report, QualityPolicy.STRICT)


def test_table_detection() -> None:
    table = "| id | name |\n|---|---|\n| 1 | اسم |"
    report = assess_quality([_doc(table)], file_type="csv")
    assert report.checks.tables_detected is True
    assert report.warnings == ()
    assert report.status is QualityStatus.PASS

    fenced = "```\n|---|---|\n```"
    assert assess_quality([_doc(fenced)], file_type="md").checks.tables_detected is False


def test_empty_documents_fail() -> None:
    for documents in ([], [_doc("")], [_doc(" \n\t\n")]):
        report = assess_quality(documents, file_type="md")
        assert report.status is QualityStatus.FAIL
        assert report.quality_score == 0.0
        assert report.checks.empty_content is True
        assert report.checks.pages_failed is None
        assert report.checks.ocr_required is None
        assert report.warnings == (WarningCode.EMPTY_CONTENT,)
        assert report.language == ()


# ---------------------------------------------------------------------------
# Page statistics (PDF)
# ---------------------------------------------------------------------------
def test_partial_failed_pages_warn() -> None:
    stats = PageStats(pages_total=3, per_page_chars=(100, 0, 50))
    assert stats.pages_failed == 1
    assert stats.all_pages_failed is False

    report = assess_quality([_doc(AR_PARAGRAPH)], file_type="pdf", page_stats=stats)
    assert report.checks.pages_failed is True
    assert report.checks.ocr_required is False
    assert report.warnings == (WarningCode.PAGES_FAILED,)
    assert report.metrics.pages_total == 3
    assert report.metrics.pages_failed == 1
    assert report.status is QualityStatus.WARNING
    assert report.quality_score == 0.85


def test_all_pages_failed_without_ocr_fails_with_ocr_required() -> None:
    stats = PageStats(pages_total=2, per_page_chars=(0, 5))
    assert stats.all_pages_failed is True

    report = assess_quality(
        [_doc(f"{AR_PARAGRAPH} ok")], file_type="pdf", page_stats=stats, ocr_enabled=False
    )
    assert report.checks.pages_failed is True
    assert report.checks.ocr_required is True
    assert report.warnings == (WarningCode.OCR_REQUIRED, WarningCode.PAGES_FAILED)
    assert report.status is QualityStatus.FAIL
    assert report.quality_score == 0.05


def test_all_pages_failed_with_ocr_enabled_fails_without_ocr_required() -> None:
    stats = PageStats(pages_total=2, per_page_chars=(0, 5))
    report = assess_quality(
        [_doc(f"{AR_PARAGRAPH} ok")], file_type="pdf", page_stats=stats, ocr_enabled=True
    )
    assert report.checks.pages_failed is True
    assert report.checks.ocr_required is False
    assert report.warnings == (WarningCode.PAGES_FAILED,)
    assert report.status is QualityStatus.FAIL


def test_page_stats_are_ignored_for_non_pdf_sources() -> None:
    stats = PageStats(pages_total=1, per_page_chars=(0,))
    report = assess_quality([_doc(AR_PARAGRAPH)], file_type="md", page_stats=stats)
    assert report.checks.pages_failed is None
    assert report.checks.ocr_required is None
    assert report.metrics.pages_total is None
    assert report.metrics.pages_failed is None
    assert report.warnings == ()


def test_page_stats_contract() -> None:
    assert PageStats(pages_total=1, per_page_chars=(PAGE_MIN_CHARS - 1,)).pages_failed == 1
    assert PageStats(pages_total=1, per_page_chars=(PAGE_MIN_CHARS,)).pages_failed == 0
    empty = PageStats(pages_total=0, per_page_chars=())
    assert empty.pages_failed == 0
    assert empty.all_pages_failed is False

    with pytest.raises(ValidationError):
        PageStats(pages_total=2, per_page_chars=(10,))
    with pytest.raises(ValidationError):
        PageStats(pages_total=1, per_page_chars=(-1,))
    with pytest.raises(ValidationError):
        PageStats(pages_total=-1, per_page_chars=())


# ---------------------------------------------------------------------------
# JSON contract and quality gate
# ---------------------------------------------------------------------------
def test_report_json_contract() -> None:
    payload = _warning_report().model_dump(mode="json")
    assert set(payload) == {
        "status",
        "quality_score",
        "language",
        "checks",
        "metrics",
        "warnings",
        "score_version",
    }
    assert payload["status"] == "warning"
    assert payload["language"] == ["ar"]
    assert payload["warnings"] == ["possible_rtl_extraction_issue"]
    assert payload["score_version"] == "2"
    assert set(payload["checks"]) == {
        "empty_content",
        "arabic_text_valid",
        "possible_rtl_reversal",
        "suspected_text_order_corruption",
        "corrupted_characters",
        "mixed_language",
        "mixed_direction_content",
        "tables_detected",
        "pages_failed",
        "ocr_required",
    }
    assert set(payload["metrics"]) == {
        "char_count",
        "word_count",
        "arabic_ratio",
        "latin_ratio",
        "corrupted_chars",
        "presentation_form_chars",
        "rtl_suspect_lines",
        "mixed_script_lines",
        "text_order_suspect_lines",
        "pages_total",
        "pages_failed",
    }


def test_non_pdf_report_uses_null_for_unavailable_page_checks() -> None:
    payload = assess_quality([_doc(AR_PARAGRAPH)], file_type="md").model_dump(mode="json")
    assert payload["checks"]["pages_failed"] is None
    assert payload["checks"]["ocr_required"] is None
    assert payload["metrics"]["pages_total"] is None
    assert payload["metrics"]["pages_failed"] is None
    # Descriptive flags stay booleans even when false.
    assert payload["checks"]["mixed_language"] is False
    assert payload["checks"]["mixed_direction_content"] is False
    assert payload["checks"]["tables_detected"] is False


def test_enforce_quality_policies() -> None:
    passing = assess_quality([_doc(AR_PARAGRAPH)], file_type="md")
    warning = _warning_report()
    failing = _failing_report()
    assert warning.status is QualityStatus.WARNING
    assert failing.status is QualityStatus.FAIL

    enforce_quality(passing, QualityPolicy.DEFAULT)
    enforce_quality(passing, QualityPolicy.STRICT)
    enforce_quality(passing, QualityPolicy.FORCE)

    enforce_quality(warning, QualityPolicy.DEFAULT)
    enforce_quality(warning, QualityPolicy.FORCE)
    with pytest.raises(QualityError) as exc_info:
        enforce_quality(warning, QualityPolicy.STRICT)
    assert exc_info.value.code == "quality_failed"
    assert exc_info.value.report is warning
    assert "possible_rtl_extraction_issue" in exc_info.value.message

    enforce_quality(failing, QualityPolicy.FORCE)
    for policy in (QualityPolicy.DEFAULT, QualityPolicy.STRICT):
        with pytest.raises(QualityError) as exc_info:
            enforce_quality(failing, policy)
        assert exc_info.value.code == "quality_failed"
        assert exc_info.value.report is failing
        assert "ocr_required" in exc_info.value.message
