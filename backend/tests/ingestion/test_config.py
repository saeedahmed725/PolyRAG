from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.helpers import ALLOWED_EXTENSIONS


def test_default_settings() -> None:
    settings = Settings()
    assert settings.allowed_extensions == ALLOWED_EXTENSIONS
    assert settings.url_allow_private is False
    assert settings.docling_ocr_enabled is False
    assert settings.chunk_size == 600
    assert settings.chunk_overlap == 100
    assert settings.doc_max_len == 1024
    assert settings.special_overhead == 2


def test_chunking_settings_are_configurable() -> None:
    settings = Settings(chunk_size=750, chunk_overlap=120, doc_max_len=2048, special_overhead=4)
    assert settings.chunk_size == 750
    assert settings.chunk_overlap == 120
    assert settings.doc_max_len == 2048
    assert settings.special_overhead == 4


def test_invalid_chunking_settings_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(chunk_size=0)
    with pytest.raises(ValidationError):
        Settings(chunk_size=100, chunk_overlap=100)
    with pytest.raises(ValidationError):
        Settings(chunk_overlap=-1)
    with pytest.raises(ValidationError):
        Settings(doc_max_len=10, special_overhead=10)
    with pytest.raises(ValidationError):
        Settings(special_overhead=-1)


def test_allowed_extensions_are_normalized_and_deduplicated() -> None:
    settings = Settings(allowed_extensions=(".PDF", " .html ", ".pdf"))
    assert settings.allowed_extensions == (".pdf", ".html")


def test_allowed_extensions_reject_unknown_or_dotless_values() -> None:
    with pytest.raises(ValidationError) as exc_info:
        Settings(allowed_extensions=("pdf",))
    assert "unsupported extension" in str(exc_info.value)

    with pytest.raises(ValidationError):
        Settings(allowed_extensions=(".pdf", ".exe"))


def test_allowed_extensions_empty_tuple_is_allowed() -> None:
    assert Settings(allowed_extensions=()).allowed_extensions == ()


def test_invalid_numeric_settings_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(max_file_bytes=0)
    with pytest.raises(ValidationError):
        Settings(url_timeout_seconds=0)
    with pytest.raises(ValidationError):
        Settings(url_max_redirects=-1)
