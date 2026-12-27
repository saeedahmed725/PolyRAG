from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from helpers import AR_PARAGRAPH, AR_TITLE, has_arabic, normalize_markdown_content
from langchain_core.documents import Document

from app.core.config import Settings
from app.ingestion.parsers import docling_parser
from app.ingestion.parsers.base import SourceInput
from app.ingestion.parsers.docling_parser import DoclingParser
from app.ingestion.parsers.errors import EmptyContent, NeedsOCR, ParseError, PasswordRequired
from app.ingestion.pipeline import load_source, load_source_report, main
from app.ingestion.quality import QualityStatus, WarningCode

SUPPORTED_FIXTURES = [
    ("sample.pdf", "pdf", "MARKER_PDF", AR_TITLE),
    ("sample.docx", "docx", "MARKER_DOCX", AR_TITLE),
    ("sample.pptx", "pptx", "MARKER_PPTX", AR_TITLE),
    ("sample.xlsx", "xlsx", "MARKER_XLSX", None),
    ("sample.html", "html", "MARKER_HTML", AR_TITLE),
    ("sample.md", "md", "MARKER_MD", AR_TITLE),
    ("sample.csv", "csv", "MARKER_CSV", None),
    ("sample.epub", "epub", "MARKER_EPUB", AR_TITLE),
    ("sample.tex", "latex", "MARKER_TEX", AR_TITLE),
]

EXACT_ARABIC_PARAGRAPH_FIXTURES = [
    "sample.pdf",
    "sample.docx",
    "sample.pptx",
    "sample.html",
    "sample.md",
    "sample.epub",
    "sample.tex",
]


@pytest.mark.parametrize(
    ("fixture_name", "expected_type", "marker", "expected_title"),
    SUPPORTED_FIXTURES,
)
def test_each_supported_type_produces_markdown_document(
    fixtures_dir: Path,
    fixture_name: str,
    expected_type: str,
    marker: str,
    expected_title: str | None,
) -> None:
    path = fixtures_dir / fixture_name
    documents = load_source(SourceInput.from_path(path))

    assert len(documents) == 1
    doc = documents[0]
    content = normalize_markdown_content(doc.page_content)

    assert marker in content
    assert has_arabic(content), f"{fixture_name}: no Arabic characters in extracted content"
    assert doc.metadata["source"] == str(path)
    assert doc.metadata["file_name"] == fixture_name
    assert doc.metadata["file_type"] == expected_type
    assert set(doc.metadata) == {"source", "file_name", "file_type", "title"}
    assert doc.metadata["title"] == expected_title


@pytest.mark.parametrize("fixture_name", EXACT_ARABIC_PARAGRAPH_FIXTURES)
def test_arabic_paragraph_is_extracted_exactly(fixtures_dir: Path, fixture_name: str) -> None:
    documents = load_source(SourceInput.from_path(fixtures_dir / fixture_name))
    content = normalize_markdown_content(documents[0].page_content)
    assert AR_PARAGRAPH in content


# ---------------------------------------------------------------------------
# PDF fixtures: RTL layout, mixed direction, page stats, tables, encryption
# ---------------------------------------------------------------------------
def test_rtl_pdf_fixture_has_exact_arabic_and_clean_report(fixtures_dir: Path) -> None:
    path = fixtures_dir / "sample.pdf"
    result = load_source_report(SourceInput.from_path(path))
    doc = result.documents[0]
    content = normalize_markdown_content(doc.page_content)

    assert doc.metadata["title"] == AR_TITLE
    assert f"## {AR_TITLE}" in content
    assert AR_PARAGRAPH in content

    quality = result.quality
    assert quality.status is QualityStatus.PASS
    assert quality.quality_score == 1.0
    assert quality.warnings == ()
    assert quality.language == ("ar", "en")
    assert quality.checks.mixed_language is True
    # The heading mixes Arabic with "PolyRAG": descriptive flag only.
    assert quality.checks.mixed_direction_content is True
    assert quality.checks.possible_rtl_reversal is False
    assert quality.checks.suspected_text_order_corruption is False
    assert quality.metrics.mixed_script_lines == 1
    assert quality.metrics.text_order_suspect_lines == 0
    assert quality.checks.pages_failed is False
    assert quality.checks.ocr_required is False
    assert quality.metrics.pages_total == 1
    assert quality.metrics.pages_failed == 0


def test_mixed_pdf_flags_suspected_text_order_corruption(fixtures_dir: Path) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "mixed.pdf"))
    doc = result.documents[0]
    content = normalize_markdown_content(doc.page_content)

    assert doc.metadata["title"] == "مستند مختلط عربي وإنجليزي"
    assert "MARKER_MIXED" in content
    assert "هذا نص عربي مع" in content
    assert "English" in content

    quality = result.quality
    assert quality.status is QualityStatus.WARNING
    assert quality.checks.mixed_language is True
    assert quality.checks.mixed_direction_content is True
    assert quality.checks.suspected_text_order_corruption is True
    assert quality.warnings == (WarningCode.SUSPECTED_TEXT_ORDER_CORRUPTION,)
    assert quality.metrics.mixed_script_lines == 2
    assert quality.metrics.text_order_suspect_lines == 2
    assert quality.quality_score == 0.85


def test_multipage_pdf_reports_page_stats(fixtures_dir: Path) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "multipage.pdf"))
    content = normalize_markdown_content(result.documents[0].page_content)

    for marker in ("MULTIPAGE_PAGE_ONE", "MULTIPAGE_PAGE_TWO", "MULTIPAGE_PAGE_THREE"):
        assert marker in content

    quality = result.quality
    assert quality.status is QualityStatus.PASS
    assert quality.metrics.pages_total == 3
    assert quality.metrics.pages_failed == 0
    assert quality.checks.pages_failed is False
    assert quality.checks.ocr_required is False
    assert quality.warnings == ()


def test_table_pdf_exports_markdown_table_and_flags_rtl_issue(fixtures_dir: Path) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "table.pdf"))
    doc = result.documents[0]
    content = normalize_markdown_content(doc.page_content)
    lines = content.splitlines()

    assert doc.metadata["title"] == "جدول تجريبي"
    assert "MARKER_TABLE" in content
    assert "MARKER_TABLE_ROW_ONE" in content
    assert "MARKER_TABLE_ROW_TWO" in content
    assert any(line.startswith("|") and "---" in line for line in lines)
    assert any("|" in line and "Second item" in line for line in lines)

    quality = result.quality
    assert quality.checks.tables_detected is True
    assert quality.status is QualityStatus.WARNING
    assert quality.warnings == (WarningCode.POSSIBLE_RTL_EXTRACTION_ISSUE,)
    assert quality.metrics.rtl_suspect_lines == 1

    # Known Docling limitation recorded against the source fixture: the Arabic
    # cell "الاسم الأول" comes out word-reversed and the columns are reordered.
    # We surface the warning instead of post-processing the text.
    assert "الأول الاسم" in content
    assert "الاسم الأول" not in content


def test_page_stats_do_not_log_deprecated_table_export(
    fixtures_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        table_result = load_source_report(SourceInput.from_path(fixtures_dir / "table.pdf"))
        xlsx_result = load_source_report(SourceInput.from_path(fixtures_dir / "sample.xlsx"))

    assert table_result.quality.metrics.pages_total == 1
    assert xlsx_result.quality.status is QualityStatus.PASS
    assert "export_to_markdown() without" not in caplog.text


def test_encrypted_pdf_raises_password_required(fixtures_dir: Path) -> None:
    with pytest.raises(PasswordRequired) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "encrypted.pdf"))
    assert isinstance(exc_info.value, ParseError)
    assert exc_info.value.code == "password_required"
    assert "encrypted" in exc_info.value.message.lower()
    assert "encrypted.pdf" in exc_info.value.message
    assert "polyrag_" not in exc_info.value.message


def test_html_javascript_is_not_executed(fixtures_dir: Path, tmp_path: Path) -> None:
    static_and_script = tmp_path / "static_and_script.html"
    static_and_script.write_text(
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        "<title>Static plus script</title></head>"
        "<body><p>Static body marker STATIC_MARKER.</p>"
        '<script>var secret = "SCRIPT_ONLY_MARKER";</script></body></html>',
        encoding="utf-8",
    )
    result = load_source_report(SourceInput.from_path(static_and_script))
    content = normalize_markdown_content(result.documents[0].page_content)
    assert "STATIC_MARKER" in content
    assert "SCRIPT_ONLY_MARKER" not in content
    assert result.documents[0].metadata["title"] == "Static plus script"

    script_only = tmp_path / "script_only.html"
    script_only.write_text(
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Script only</title></head>'
        '<body><div id="root"></div><script>document.getElementById("root").textContent = '
        '"SCRIPT_ONLY_MARKER";</script></body></html>',
        encoding="utf-8",
    )
    with pytest.raises(EmptyContent) as exc_info:
        load_source(SourceInput.from_path(script_only))
    assert exc_info.value.code == "empty_content"


# ---------------------------------------------------------------------------
# Other formats
# ---------------------------------------------------------------------------
def test_markdown_fixture_output_keeps_headings_and_lists(fixtures_dir: Path) -> None:
    documents = load_source(SourceInput.from_path(fixtures_dir / "sample.md"))
    content = documents[0].page_content
    assert content.startswith("# ")
    assert "\n## قسم إنجليزي\n" in content
    assert "- العنصر الأول" in content


def test_html_fixture_table_is_exported_as_markdown_table(fixtures_dir: Path) -> None:
    documents = load_source(SourceInput.from_path(fixtures_dir / "sample.html"))
    content = documents[0].page_content
    assert "|" in content and "الاسم الأول" in content


def test_csv_and_xlsx_are_exported_as_markdown_tables(fixtures_dir: Path) -> None:
    csv_doc = load_source(SourceInput.from_path(fixtures_dir / "sample.csv"))[0]
    xlsx_doc = load_source(SourceInput.from_path(fixtures_dir / "sample.xlsx"))[0]
    assert csv_doc.page_content.lstrip().startswith("|")
    assert xlsx_doc.page_content.lstrip().startswith("|")


def test_whitespace_only_file_raises_empty_content(fixtures_dir: Path) -> None:
    with pytest.raises(EmptyContent) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "whitespace.md"))
    assert exc_info.value.code == "empty_content"


def test_zero_byte_file_raises_empty_content(fixtures_dir: Path) -> None:
    with pytest.raises(EmptyContent) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "zero.md"))
    assert exc_info.value.code == "empty_content"


def test_scanned_pdf_without_text_raises_needs_ocr(fixtures_dir: Path) -> None:
    with pytest.raises(NeedsOCR) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "blank.pdf"))
    assert exc_info.value.code == "needs_ocr"


def test_corrupt_pdf_raises_parse_error(fixtures_dir: Path) -> None:
    with pytest.raises(ParseError) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "broken.pdf"))
    assert not isinstance(exc_info.value, PasswordRequired)
    assert exc_info.value.code == "parse_error"
    assert "broken.pdf" in exc_info.value.message
    assert "polyrag_" not in exc_info.value.message


class _EmptyParser:
    def parse(self, path: Path) -> list[Document]:
        return []


@pytest.mark.parametrize(
    ("ocr_enabled", "expected_error", "message_part"),
    [
        (False, NeedsOCR, "OCR is disabled"),
        (True, EmptyContent, "even with OCR enabled"),
    ],
)
def test_pdf_without_text_message_depends_on_ocr_setting(
    fixtures_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    ocr_enabled: bool,
    expected_error: type[Exception],
    message_part: str,
) -> None:
    monkeypatch.setattr(
        "app.ingestion.pipeline.get_parser", lambda file_type, settings=None: _EmptyParser()
    )
    settings = Settings(docling_ocr_enabled=ocr_enabled)
    with pytest.raises(expected_error) as exc_info:
        load_source(SourceInput.from_path(fixtures_dir / "blank.pdf"), settings)
    assert message_part in str(exc_info.value)


def test_html_title_fallback_reaches_cli_json_output(
    fixtures_dir: Path, tmp_path: Path, capsys
) -> None:
    html_path = tmp_path / "title_only.html"
    html_path.write_text(
        '<!DOCTYPE html><html lang="ar"><head><meta charset="utf-8">'
        "<title>عنوان الصفحة فقط</title></head>"
        "<body><p>هذا مستند اختباري عربي للتحقق من قراءة المحتوى واستخراج النص.</p></body></html>",
        encoding="utf-8",
    )
    exit_code = main(["load", str(html_path), "--json"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    assert payload["documents"][0]["metadata"]["title"] == "عنوان الصفحة فقط"
    assert payload["quality"]["status"] == "pass"
    assert payload["quality"]["checks"]["pages_failed"] is None
    assert payload["quality"]["checks"]["ocr_required"] is None
    assert payload["quality"]["metrics"]["pages_total"] is None


def test_docling_converter_is_cached_per_ocr_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[bool] = []
    sentinel = object()

    def fake_create_converter(ocr_enabled: bool) -> object:
        created.append(ocr_enabled)
        return sentinel

    monkeypatch.setattr(docling_parser, "_create_converter", fake_create_converter)
    monkeypatch.setattr(docling_parser, "_CONVERTERS", {})

    parser_a = DoclingParser(Settings(docling_ocr_enabled=False))
    parser_b = DoclingParser(Settings(docling_ocr_enabled=False))
    assert parser_a._get_converter() is sentinel
    assert parser_b._get_converter() is sentinel
    assert created == [False]

    parser_c = DoclingParser(Settings(docling_ocr_enabled=True))
    assert parser_c._get_converter() is sentinel
    assert created == [False, True]
