from __future__ import annotations

import pytest

from app.core.helpers import (
    ALLOWED_EXTENSIONS,
    EXTENSION_TO_TYPE,
    TYPE_TO_EXTENSION,
    allowed_file_types,
    canonical_extension,
    file_name_from_url,
    file_type_from_name,
    is_http_url,
    normalize_suffix,
)


def test_allowed_extensions_cover_every_mapped_extension() -> None:
    assert set(ALLOWED_EXTENSIONS) == set(EXTENSION_TO_TYPE)
    assert set(EXTENSION_TO_TYPE) == set(TYPE_TO_EXTENSION.values()) | {".htm"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("report.PDF", ".pdf"),
        ("/tmp/archive.tar.gz", ".gz"),
        ("README", ""),
        (r"C:\docs\ملف.md", ".md"),
    ],
)
def test_normalize_suffix(value: str, expected: str) -> None:
    assert normalize_suffix(value) == expected


def test_file_type_from_name() -> None:
    assert file_type_from_name("chapter.TEX") == "latex"
    assert file_type_from_name("page.htm") == "html"
    assert file_type_from_name("notes.txt") is None


def test_canonical_extension() -> None:
    assert canonical_extension("latex") == ".tex"
    assert canonical_extension("html") == ".html"


def test_allowed_file_types_none_means_unrestricted() -> None:
    assert allowed_file_types(None) is None


def test_allowed_file_types_maps_aliases_and_ignores_unknown_extensions() -> None:
    assert allowed_file_types((".htm",)) == frozenset({"html"})
    assert allowed_file_types((".PDF", ".txt")) == frozenset({"pdf"})
    assert allowed_file_types(()) == frozenset()


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/files/report.pdf", "report.pdf"),
        ("https://example.com/files/report.pdf?download=1", "report.pdf"),
        ("https://example.com/files/%D9%85%D9%84%D9%81.pdf", "ملف.pdf"),
        ("https://example.com/", "download"),
        ("https://example.com", "download"),
        # Percent-encoded separators / dot segments must not survive as a path.
        ("https://e.com/%2e%2e%2f%2e%2e%2fetc%2fpasswd.pdf", "passwd.pdf"),
        ("https://e.com/%2e%2e%5c%2e%2e%5cwindows%5cwin.ini", "win.ini"),
        ("https://e.com/dir/%2e%2e/", "download"),
        ("https://e.com/..", "download"),
        ("https://e.com/%00evil.pdf", "evil.pdf"),
        ("https://e.com/" + "a" * 300 + ".pdf", "a" * 251 + ".pdf"),
    ],
)
def test_file_name_from_url(url: str, expected: str) -> None:
    assert file_name_from_url(url) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://example.com/a.pdf", True),
        ("HTTPS://example.com/a.pdf", True),
        ("  http://example.com/a.pdf", True),
        ("ftp://example.com/a.pdf", False),
        ("C:\\docs\\a.pdf", False),
        ("", False),
    ],
)
def test_is_http_url(value: str, expected: bool) -> None:
    assert is_http_url(value) is expected
