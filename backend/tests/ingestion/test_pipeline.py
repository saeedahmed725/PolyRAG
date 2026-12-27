from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import AR_PARAGRAPH, AR_TITLE, normalize_markdown_content
from langchain_core.documents import Document
from pydantic import ValidationError

from app.core.config import Settings
from app.ingestion.parsers.base import SourceInput
from app.ingestion.parsers.errors import (
    InputTooLarge,
    InvalidInput,
    UnsupportedInputType,
)
from app.ingestion.pipeline import (
    IngestionResult,
    load_source,
    load_source_report,
    main,
)
from app.ingestion.quality import QualityError, QualityStatus, assess_quality


# ---------------------------------------------------------------------------
# SourceInput contract
# ---------------------------------------------------------------------------
def test_source_input_from_path() -> None:
    source = SourceInput.from_path("documents/report.pdf")
    assert source.kind == "file"
    assert source.path == Path("documents/report.pdf")
    assert source.url is None


def test_source_input_from_url() -> None:
    source = SourceInput.from_url("https://example.com/report.pdf")
    assert source.kind == "url"
    assert source.url == "https://example.com/report.pdf"
    assert source.path is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "file"},
        {"kind": "file", "path": "a.md", "url": "https://example.com/a.md"},
        {"kind": "url"},
        {"kind": "url", "url": ""},
        {"kind": "url", "url": "https://example.com/a.md", "path": "a.md"},
        {"kind": "other", "path": "a.md"},
    ],
)
def test_source_input_rejects_invalid_shapes(kwargs: dict) -> None:
    with pytest.raises(ValidationError):
        SourceInput(**kwargs)


# ---------------------------------------------------------------------------
# load_source orchestration errors
# ---------------------------------------------------------------------------
def test_missing_file_raises_invalid_input(tmp_path: Path) -> None:
    with pytest.raises(InvalidInput):
        load_source(SourceInput.from_path(tmp_path / "nope.md"))


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(UnsupportedInputType) as exc_info:
        load_source(SourceInput.from_path(path))
    assert exc_info.value.code == "unsupported_input_type"


def test_oversized_file_raises_input_too_large(tmp_path: Path) -> None:
    path = tmp_path / "big.md"
    path.write_text("0123456789A", encoding="utf-8")
    with pytest.raises(InputTooLarge):
        load_source(SourceInput.from_path(path), Settings(max_file_bytes=10))


def test_settings_allowed_extensions_restrict_local_files(fixtures_dir: Path) -> None:
    settings = Settings(allowed_extensions=(".pdf",))
    with pytest.raises(UnsupportedInputType):
        load_source(SourceInput.from_path(fixtures_dir / "sample.md"), settings)


def test_local_file_metadata_uses_given_path(fixtures_dir: Path) -> None:
    path = fixtures_dir / "sample.md"
    docs = load_source(SourceInput.from_path(path))
    assert docs[0].metadata["source"] == str(path)
    assert docs[0].metadata["file_name"] == "sample.md"
    assert docs[0].metadata["file_type"] == "md"
    assert docs[0].metadata["title"] == AR_TITLE


# ---------------------------------------------------------------------------
# Quality report + gate integration
# ---------------------------------------------------------------------------
def test_load_source_report_keeps_metadata_contract(fixtures_dir: Path) -> None:
    path = fixtures_dir / "sample.pdf"
    result = load_source_report(SourceInput.from_path(path))
    assert isinstance(result, IngestionResult)
    assert len(result.documents) == 1
    assert result.documents[0].metadata == {
        "source": str(path),
        "file_name": "sample.pdf",
        "file_type": "pdf",
        "title": AR_TITLE,
    }
    assert result.quality.status is QualityStatus.PASS
    assert result.quality.metrics.pages_total == 1


def test_load_source_allows_quality_warnings_by_default(fixtures_dir: Path) -> None:
    path = fixtures_dir / "mixed.pdf"
    result = load_source_report(SourceInput.from_path(path))
    assert result.quality.status is QualityStatus.WARNING
    documents = load_source(SourceInput.from_path(path))
    assert len(documents) == 1
    assert "MARKER_MIXED" in normalize_markdown_content(documents[0].page_content)


def test_load_source_applies_default_quality_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    documents = [
        Document(
            page_content=AR_PARAGRAPH,
            metadata={
                "source": "x.md",
                "file_name": "x.md",
                "file_type": "md",
                "title": None,
            },
        )
    ]
    failing = assess_quality([], file_type="md")
    monkeypatch.setattr(
        "app.ingestion.pipeline.load_source_report",
        lambda source, settings=None: IngestionResult(documents=documents, quality=failing),
    )
    with pytest.raises(QualityError) as exc_info:
        load_source(SourceInput.from_path(tmp_path / "x.md"))
    assert exc_info.value.code == "quality_failed"
    assert exc_info.value.report is failing


# ---------------------------------------------------------------------------
# CLI: python -m app.ingestion.pipeline load <path|url>
# ---------------------------------------------------------------------------
def test_cli_json_output_for_local_file(fixtures_dir: Path, capsys) -> None:
    path = fixtures_dir / "sample.md"
    exit_code = main(["load", str(path), "--json"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    assert set(payload) == {"documents", "quality"}
    assert len(payload["documents"]) == 1
    doc = payload["documents"][0]
    assert doc["metadata"]["file_type"] == "md"
    assert doc["metadata"]["file_name"] == "sample.md"
    assert "MARKER_MD" in normalize_markdown_content(doc["page_content"])
    quality = payload["quality"]
    assert quality["status"] == "pass"
    assert quality["quality_score"] == 1.0
    assert quality["language"] == ["ar", "en"]
    assert quality["warnings"] == []
    assert quality["score_version"] == "2"
    assert quality["checks"]["empty_content"] is False
    assert quality["checks"]["pages_failed"] is None
    assert quality["checks"]["ocr_required"] is None
    assert quality["metrics"]["pages_total"] is None
    assert quality["metrics"]["pages_failed"] is None
    assert quality["metrics"]["char_count"] > 0


def test_cli_human_output_for_local_file(fixtures_dir: Path, capsys) -> None:
    path = fixtures_dir / "sample.md"
    exit_code = main(["load", str(path)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "documents: 1" in captured.out
    assert "quality: status=pass | score=1.00 | language=ar+en" in captured.out
    assert "file_type: md" in captured.out
    assert "--- content ---" in captured.out


def test_cli_json_reports_quality_warning(fixtures_dir: Path, capsys) -> None:
    exit_code = main(["load", str(fixtures_dir / "mixed.pdf"), "--json"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    quality = payload["quality"]
    assert quality["status"] == "warning"
    assert quality["quality_score"] == 0.85
    assert quality["warnings"] == ["suspected_text_order_corruption"]
    assert quality["checks"]["mixed_language"] is True
    assert quality["checks"]["mixed_direction_content"] is True
    assert quality["checks"]["suspected_text_order_corruption"] is True
    assert quality["metrics"]["mixed_script_lines"] == 2
    assert quality["metrics"]["text_order_suspect_lines"] == 2
    assert quality["metrics"]["pages_total"] == 1
    assert captured.err == ""


def test_cli_strict_quality_blocks_warnings(fixtures_dir: Path, capsys) -> None:
    exit_code = main(["load", str(fixtures_dir / "mixed.pdf"), "--strict-quality"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "warnings=suspected_text_order_corruption" in captured.out
    assert "[quality_failed]" in captured.err
    assert "suspected_text_order_corruption" in captured.err
    assert "Traceback" not in captured.err


def test_cli_strict_quality_accepts_healthy_mixed_technical_text(tmp_path: Path, capsys) -> None:
    path = tmp_path / "technical.md"
    path.write_text(
        "# دليل تقني\n\n"
        "نستخدم Google Play وApp Store لتوزيع التطبيق، وندعم PDF وDOCX وXLSX.\n\n"
        "تدعم المنصة 3 لغات وتعمل عبر HTTPS مع TLS 1.3.\n",
        encoding="utf-8",
    )
    exit_code = main(["load", str(path), "--json", "--strict-quality"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    quality = payload["quality"]
    assert quality["status"] == "pass"
    assert quality["quality_score"] == 1.0
    assert quality["warnings"] == []
    assert quality["checks"]["mixed_language"] is True
    assert quality["checks"]["mixed_direction_content"] is True
    assert quality["checks"]["suspected_text_order_corruption"] is False
    assert captured.err == ""


def test_cli_error_for_unsupported_file(tmp_path: Path, capsys) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    exit_code = main(["load", str(path)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "[unsupported_input_type]" in captured.err


def test_cli_error_for_missing_file(tmp_path: Path, capsys) -> None:
    exit_code = main(["load", str(tmp_path / "missing.md")])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "[invalid_input]" in captured.err


def test_cli_max_bytes_override(fixtures_dir: Path, capsys) -> None:
    exit_code = main(["load", str(fixtures_dir / "sample.md"), "--max-bytes", "10"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "[input_too_large]" in captured.err


def test_cli_missing_arguments_exits_with_usage_error() -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["load"])
    assert exc_info.value.code == 2


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--max-bytes", "0"),
        ("--max-bytes", "-5"),
        ("--max-bytes", "abc"),
        ("--timeout", "0"),
        ("--timeout", "-1"),
        ("--timeout", "nan"),
        ("--timeout", "inf"),
        ("--timeout", "abc"),
    ],
)
def test_cli_rejects_invalid_numeric_overrides(
    fixtures_dir: Path, capsys, flag: str, value: str
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["load", str(fixtures_dir / "sample.md"), flag, value])
    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert flag in captured.err
    assert "Traceback" not in captured.err


def test_cli_converts_invalid_settings_to_clean_error(
    fixtures_dir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POLYRAG_URL_TIMEOUT_SECONDS", "0")
    exit_code = main(["load", str(fixtures_dir / "sample.md")])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error: invalid settings:" in captured.err
    assert "Traceback" not in captured.err
