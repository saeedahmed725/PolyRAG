from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from app.core.helpers import (
    EXTENSION_TO_TYPE,
    SUPPORTED_FILE_TYPES,
    TYPE_TO_EXTENSION,
    file_type_from_mime,
    file_type_from_name,
)
from app.ingestion.parsers.errors import UnsupportedInputType
from app.ingestion.parsers.registry import (
    detect_file_type_for_local,
    detect_file_type_for_url,
    get_parser,
    sniff_file_type,
)


@pytest.mark.parametrize(
    ("suffix", "expected"),
    [
        (".pdf", "pdf"),
        (".docx", "docx"),
        (".pptx", "pptx"),
        (".xlsx", "xlsx"),
        (".html", "html"),
        (".htm", "html"),
        (".md", "md"),
        (".csv", "csv"),
        (".epub", "epub"),
        (".tex", "latex"),
        (".PDF", "pdf"),  # case-insensitive
    ],
)
def test_extension_to_file_type(suffix: str, expected: str) -> None:
    assert file_type_from_name(f"document{suffix}") == expected
    assert detect_file_type_for_local(Path(f"document{suffix}")) == expected


def test_extension_map_covers_exactly_the_supported_types() -> None:
    assert set(EXTENSION_TO_TYPE.values()) == set(SUPPORTED_FILE_TYPES)
    assert set(TYPE_TO_EXTENSION) == set(SUPPORTED_FILE_TYPES)
    assert set(SUPPORTED_FILE_TYPES) == {
        "pdf",
        "docx",
        "pptx",
        "xlsx",
        "html",
        "md",
        "csv",
        "epub",
        "latex",
    }


@pytest.mark.parametrize(
    "name",
    [
        "notes.txt",
        "data.json",
        "script.py",
        "old.doc",
        "old.xls",
        "old.ppt",
        "doc.rtf",
        "README",
        "archive.zip",
    ],
)
def test_unsupported_extensions_are_rejected(name: str) -> None:
    with pytest.raises(UnsupportedInputType) as exc_info:
        detect_file_type_for_local(Path(name))
    assert exc_info.value.code == "unsupported_input_type"


def test_allowed_extensions_filter_is_enforced(tmp_path: Path) -> None:
    path = tmp_path / "sample.md"
    path.write_text("# hi", encoding="utf-8")
    with pytest.raises(UnsupportedInputType):
        detect_file_type_for_local(path, allowed_extensions=(".pdf", ".html"))
    assert detect_file_type_for_local(path, allowed_extensions=(".md",)) == "md"


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("application/pdf", "pdf"),
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
        (
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "pptx",
        ),
        (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xlsx",
        ),
        ("text/html; charset=utf-8", "html"),
        ("application/xhtml+xml", "html"),
        ("text/markdown", "md"),
        ("text/csv; charset=utf-8", "csv"),
        ("application/epub+zip", "epub"),
        ("application/x-latex", "latex"),
        ("text/x-tex", "latex"),
        ("application/octet-stream", None),
        (None, None),
        ("", None),
    ],
)
def test_mime_to_file_type(content_type: str | None, expected: str | None) -> None:
    assert file_type_from_mime(content_type) == expected


def test_sniff_pdf() -> None:
    assert sniff_file_type(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n") == "pdf"
    assert sniff_file_type(b"  \n%PDF-1.4\n") == "pdf"
    assert sniff_file_type(b"not a pdf") is None


def test_sniff_html() -> None:
    assert sniff_file_type(b"<!DOCTYPE html><html><body>x</body></html>") == "html"
    assert sniff_file_type(b"\xef\xbb\xbf<html lang='ar'><body>x</body></html>") == "html"
    assert sniff_file_type(b"# just markdown\n\n<html> is mentioned in text") is None


def test_sniff_empty_and_plain_text() -> None:
    assert sniff_file_type(b"") is None
    assert sniff_file_type(b"# Title\n\nSome text") is None


@pytest.mark.parametrize(
    ("fixture_name", "expected"),
    [
        ("sample.epub", "epub"),
        ("sample.docx", "docx"),
        ("sample.pptx", "pptx"),
        ("sample.xlsx", "xlsx"),
    ],
)
def test_sniff_zip_based_formats(fixtures_dir: Path, fixture_name: str, expected: str) -> None:
    data = (fixtures_dir / fixture_name).read_bytes()
    assert sniff_file_type(data) == expected


def test_sniff_unknown_zip_is_none() -> None:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("hello.txt", "hi")
    assert sniff_file_type(buffer.getvalue()) is None
    assert sniff_file_type(b"PK\x03\x04not really a zip") is None


def test_detect_url_prefers_sniffed_content() -> None:
    pdf_data = b"%PDF-1.7\n"
    assert (
        detect_file_type_for_url("https://example.com/download?file=x", "text/html", pdf_data)
        == "pdf"
    )


def test_detect_url_from_extension_when_content_is_plain_text() -> None:
    assert (
        detect_file_type_for_url(
            "https://example.com/docs/chapter.tex", "application/octet-stream", b"\\section{x}"
        )
        == "latex"
    )
    assert detect_file_type_for_url("https://example.com/a/sample.md", None, b"# Title") == "md"


def test_detect_url_from_content_type() -> None:
    assert (
        detect_file_type_for_url(
            "https://example.com/notes", "text/markdown; charset=utf-8", b"# Title"
        )
        == "md"
    )
    assert (
        detect_file_type_for_url("https://example.com/page", "text/html", b"<p>hello</p>") == "html"
    )


def test_detect_url_unknown_raises() -> None:
    with pytest.raises(UnsupportedInputType):
        detect_file_type_for_url(
            "https://example.com/download", "application/octet-stream", b"plain text"
        )


def test_detect_url_respects_allowed_extensions() -> None:
    with pytest.raises(UnsupportedInputType):
        detect_file_type_for_url(
            "https://example.com/page",
            "text/html",
            b"<html></html>",
            allowed_extensions=(".pdf",),
        )


@pytest.mark.parametrize("file_type", SUPPORTED_FILE_TYPES)
def test_get_parser_returns_docling_parser(file_type: str) -> None:
    parser = get_parser(file_type)  # type: ignore[arg-type]
    assert callable(parser.parse)


def test_get_parser_rejects_unknown_type() -> None:
    with pytest.raises(UnsupportedInputType):
        get_parser("txt")  # type: ignore[arg-type]


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_sniff_epub_requires_exact_mimetype() -> None:
    assert sniff_file_type(_zip_bytes({"mimetype": b"application/epub+zip\n"})) == "epub"
    assert sniff_file_type(_zip_bytes({"mimetype": b"application/epub+zip extra"})) is None


def test_sniff_epub_mimetype_read_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ingestion.parsers import registry

    data = _zip_bytes({"mimetype": b"application/epub+zip"})
    reads: list[int] = []
    original_read = zipfile.ZipExtFile.read

    def spy_read(self, n: int = -1) -> bytes:
        reads.append(n)
        return original_read(self, n)

    monkeypatch.setattr(zipfile.ZipExtFile, "read", spy_read)
    assert sniff_file_type(data) == "epub"
    assert reads == [registry._MIMETYPE_READ_LIMIT]


def test_sniff_zip_rejects_archives_with_too_many_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ingestion.parsers import registry

    data = _zip_bytes(
        {
            "word/document.xml": b"<xml/>",
            "word/a.xml": b"1",
            "word/b.xml": b"2",
            "word/c.xml": b"3",
        }
    )
    assert sniff_file_type(data) == "docx"
    monkeypatch.setattr(registry, "_MAX_ZIP_ENTRIES", 3)
    assert sniff_file_type(data) is None
