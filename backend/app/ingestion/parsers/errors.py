"""Error hierarchy for the ingestion layer.

Every error carries a stable machine-readable ``code`` so API/worker callers can
react without parsing messages.
"""

from __future__ import annotations


class IngestionError(Exception):
    """Base class for all ingestion failures."""

    code: str = "ingestion_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


class InvalidInput(IngestionError):
    """Local source path is missing, not a regular file, or otherwise unusable."""

    code = "invalid_input"


class UnsupportedInputType(IngestionError):
    """File extension / MIME / content is outside the supported Phase 1 types."""

    code = "unsupported_input_type"


class InputTooLarge(IngestionError):
    """Local file or downloaded body exceeds the configured byte cap."""

    code = "input_too_large"


class InvalidURL(IngestionError):
    """URL is malformed or uses a disallowed scheme / credentials."""

    code = "invalid_url"


class BlockedURL(IngestionError):
    """URL resolves to a non-public address (SSRF guard)."""

    code = "blocked_url"


class FetchError(IngestionError):
    """Downloading a URL failed (DNS, HTTP status, redirects, connection...)."""

    code = "fetch_error"


class FetchTimeout(IngestionError):
    """Downloading a URL exceeded the configured timeout."""

    code = "fetch_timeout"


class ParseError(IngestionError):
    """The parser failed to understand the source (corrupt file, parse failure...)."""

    code = "parse_error"


class PasswordRequired(ParseError):
    """The source is encrypted and cannot be parsed without a password."""

    code = "password_required"


class EmptyContent(IngestionError):
    """The parser produced no usable text."""

    code = "empty_content"


class NeedsOCR(IngestionError):
    """PDF has no extractable text and OCR is disabled."""

    code = "needs_ocr"
