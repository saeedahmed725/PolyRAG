from __future__ import annotations

from helpers import AR_TITLE, HTML_TITLE_ONLY

from app.ingestion.cleaning.html_title import extract_html_title


def test_extract_html_title_decodes_entities_and_collapses_whitespace() -> None:
    html = "<html><head><title>  Hello   &amp;   World  </title></head><body>x</body></html>"
    assert extract_html_title(html) == "Hello & World"


def test_extract_html_title_accepts_utf8_bytes() -> None:
    html = (
        f'<!DOCTYPE html><html lang="ar"><head><meta charset="utf-8">'
        f"<title>{AR_TITLE}</title></head><body>x</body></html>"
    ).encode()
    assert extract_html_title(html) == AR_TITLE


def test_extract_html_title_honours_declared_meta_charset() -> None:
    html = (
        "<html><head><meta charset='windows-1256'>"
        f"<title>{HTML_TITLE_ONLY}</title></head><body>x</body></html>"
    ).encode("cp1256")
    assert extract_html_title(html) == HTML_TITLE_ONLY


def test_extract_html_title_falls_back_to_utf8_for_unknown_charset() -> None:
    html = (
        '<html><head><meta charset="no-such-charset">'
        f"<title>{HTML_TITLE_ONLY}</title></head><body>x</body></html>"
    ).encode()
    assert extract_html_title(html) == HTML_TITLE_ONLY


def test_extract_html_title_missing_or_blank_returns_none() -> None:
    assert extract_html_title("<html><body><p>no title</p></body></html>") is None
    assert extract_html_title("<html><head><title>   </title></head></html>") is None
    assert extract_html_title(b"<html><body><p>no title</p></body></html>") is None


def test_extract_html_title_uses_first_title_only() -> None:
    html = "<html><head><title>First</title><title>Second</title></head></html>"
    assert extract_html_title(html) == "First"
