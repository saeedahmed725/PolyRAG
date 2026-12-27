"""Shared constants and helpers for the ingestion tests."""

from __future__ import annotations

# Keep in sync with tests/ingestion/fixtures/generate_fixtures.py.
AR_TITLE = "دليل PolyRAG التجريبي"
AR_PARAGRAPH = "هذا مستند اختباري عربي للتحقق من قراءة المحتوى واستخراج النص."
EN_PARAGRAPH = "PolyRAG ingestion fixture paragraph for multilingual extraction."
HTML_TITLE_ONLY = "عنوان الصفحة فقط"


def normalize_markdown_content(text: str) -> str:
    """Undo Docling's markdown escaping of underscores for marker assertions."""
    return text.replace("\\_", "_")


def has_arabic(text: str) -> bool:
    """Return True when ``text`` contains at least one Arabic character."""
    return any("\u0600" <= ch <= "\u06ff" for ch in text)
