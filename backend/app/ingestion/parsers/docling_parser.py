"""Docling-backed parser for every Phase 1 file type.

All supported formats go through ``langchain-docling``'s ``DoclingLoader`` with
``ExportType.MARKDOWN`` (headings are kept so the Phase 2
``MarkdownHeaderTextSplitter`` can move them into metadata). OCR is disabled by
default, so scanned PDFs produce no text and are surfaced as ``NeedsOCR``.

The ``DocumentConverter`` (and therefore the loaded Docling models) is cached
per process keyed by the OCR setting; ``DocumentConverter`` is not documented
as thread-safe, so calls into ``DoclingLoader`` are serialized with a lock.

A custom ``MetaExtractor`` attaches two sidecars to the raw metadata:

- :data:`PAGE_STATS_METADATA_KEY`: a :class:`PageStats` instance (page count
  and extracted characters per page) feeding the quality report;
- :data:`PAGE_TEXTS_METADATA_KEY`: raw per-page markdown exports
  (``export_to_markdown(page_no=n)``) used to build page spans for chunks.

The ingestion pipeline pops both keys before cleaning, so the public
``Document`` metadata contract stays untouched.

Encrypted PDFs are classified through a ``pypdfium2`` probe when Docling's
conversion fails (the probe reports an incorrect-password error), with a
message check only as a fallback. They raise :class:`PasswordRequired`
(``password_required``, a :class:`ParseError` subclass) instead of a generic
``parse_error``.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from langchain_core.documents import Document

from app.core.config import Settings, get_settings
from app.ingestion.parsers.base import Parser
from app.ingestion.parsers.errors import IngestionError, ParseError, PasswordRequired
from app.ingestion.quality.report import PageStats

PAGE_STATS_METADATA_KEY = "_polyrag_page_stats"
PAGE_TEXTS_METADATA_KEY = "_polyrag_page_texts"

_CONVERTER_LOCK = threading.Lock()
_PARSE_LOCK = threading.Lock()
_CONVERTERS: dict[bool, Any] = {}
_META_EXTRACTOR: Any = None


def _create_converter(ocr_enabled: bool) -> Any:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    pdf_options = PdfPipelineOptions(do_ocr=ocr_enabled)
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)}
    )


def _get_converter(ocr_enabled: bool) -> Any:
    with _CONVERTER_LOCK:
        converter = _CONVERTERS.get(ocr_enabled)
        if converter is None:
            converter = _create_converter(ocr_enabled)
            _CONVERTERS[ocr_enabled] = converter
        return converter


def _item_text_for_stats(item: Any, dl_doc: Any) -> str:
    text = getattr(item, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    if type(item).__name__ == "TableItem":
        export = getattr(item, "export_to_markdown", None)
        if callable(export):
            try:
                return str(export(doc=dl_doc)).strip()
            except Exception:  # noqa: BLE001 - stats must never break parsing
                return ""
    return ""


def _extract_page_stats(dl_doc: Any) -> PageStats:
    pages = sorted((getattr(dl_doc, "pages", None) or {}).keys())
    per_page: dict[int, int] = {page_no: 0 for page_no in pages}
    if pages:
        for item, _level in dl_doc.iterate_items():
            text = _item_text_for_stats(item, dl_doc)
            if not text:
                continue
            seen: set[int] = set()
            for provenance in getattr(item, "prov", None) or ():
                page_no = getattr(provenance, "page_no", None)
                if page_no in per_page and page_no not in seen:
                    per_page[page_no] += len(text)
                    seen.add(page_no)
    return PageStats(
        pages_total=len(pages),
        per_page_chars=tuple(per_page[page_no] for page_no in pages),
    )


def _extract_page_texts(dl_doc: Any) -> tuple[tuple[int, str], ...]:
    """Export raw markdown per page; empty when Docling has no pages for the doc.

    The pipeline compares the normalized joined exports against the cleaned
    markdown before trusting them as page spans (see ``compute_page_spans``).
    """
    pages = sorted((getattr(dl_doc, "pages", None) or {}).keys())
    if not pages:
        return ()
    return tuple(
        (page_no, dl_doc.export_to_markdown(image_placeholder="", page_no=page_no))
        for page_no in pages
    )


def _get_meta_extractor() -> Any:
    global _META_EXTRACTOR
    if _META_EXTRACTOR is None:
        from langchain_docling.loader import MetaExtractor

        class _PageSidecarsMetaExtractor(MetaExtractor):
            def extract_dl_doc_meta(self, file_path: str, dl_doc: Any) -> dict[str, Any]:
                return {
                    "source": file_path,
                    PAGE_STATS_METADATA_KEY: _extract_page_stats(dl_doc),
                    PAGE_TEXTS_METADATA_KEY: _extract_page_texts(dl_doc),
                }

        _META_EXTRACTOR = _PageSidecarsMetaExtractor()
    return _META_EXTRACTOR


def _pdf_requires_password(path: Path) -> bool:
    """Return True when ``pypdfium2`` says the PDF is encrypted (wrong password)."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return False
    try:
        document = pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001 - probe must never mask the real error
        return "password" in str(exc).lower()
    document.close()
    return False


def _is_encrypted_pdf_failure(path: Path, exc: Exception) -> bool:
    """Classify a Docling failure on a PDF as password-related (probe first)."""
    if path.suffix.lower() != ".pdf":
        return False
    if _pdf_requires_password(path):
        return True
    # Fallback for environments where the probe is unavailable.
    message = str(exc).lower()
    return "encrypted" in message or "requires a password" in message


class DoclingParser(Parser):
    """Turn a local file into raw markdown ``Document`` objects."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _get_converter(self) -> Any:
        return _get_converter(self._settings.docling_ocr_enabled)

    def parse(self, path: Path) -> list[Document]:
        from langchain_docling import DoclingLoader
        from langchain_docling.loader import ExportType

        try:
            with _PARSE_LOCK:
                loader = DoclingLoader(
                    file_path=str(path),
                    converter=self._get_converter(),
                    export_type=ExportType.MARKDOWN,
                    md_export_kwargs={"image_placeholder": ""},
                    meta_extractor=_get_meta_extractor(),
                )
                return list(loader.load())
        except IngestionError:
            raise
        except Exception as exc:  # Docling raises many backend-specific errors
            if _is_encrypted_pdf_failure(path, exc):
                raise PasswordRequired(
                    f"Docling failed to parse {path.name!r}: PDF is encrypted and requires a password"
                ) from exc
            raise ParseError(f"Docling failed to parse {path.name!r}: {exc}") from exc
