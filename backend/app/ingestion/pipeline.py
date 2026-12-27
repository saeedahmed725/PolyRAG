"""Ingestion pipeline: source (file or URL) -> markdown documents -> chunks.

Flow: guards (local checks / SSRF-safe download) -> type detection -> Docling
parsing (ExportType.MARKDOWN) -> markdown cleaning -> quality assessment ->
unified ``Document`` list with metadata ``{source, file_name, file_type,
title}`` plus a separate :class:`QualityReport` and page spans for Docling
sources whose per-page exports reproduce the cleaned markdown exactly.

Both local files and URL downloads are parsed from a private temporary copy
with the canonical extension, so the original source is never reopened by
Docling after validation.

Chunking lives in ``app.ingestion.chunking``: :func:`load_source_report`
returns the cleaned documents and page spans, and :func:`load_source` keeps
returning the cleaned document list after applying the default quality gate.
The CLI's ``chunk`` subcommand runs chunking on the same result using the
configurable chunking settings (``POLYRAG_CHUNK_SIZE`` etc.).

CLI:
    python -m app.ingestion.pipeline load <path|url> [--json]
        [--max-bytes N] [--timeout SECONDS] [--allow-private]
        [--strict-quality]
    python -m app.ingestion.pipeline chunk <path|url> [--json]
        [--max-bytes N] [--timeout SECONDS] [--allow-private]
        [--strict-quality] [--document-id UUID] [--workspace-id UUID]

``load --json`` emits ``{"documents": [...], "quality": {...}}`` and
``chunk --json`` emits ``{"chunks": [...], "quality": {...}}``. The CLI exits
with 1 when the quality gate rejects the result.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.helpers import (
    DEFAULT_DOWNLOAD_NAME,
    FileType,
    canonical_extension,
    is_http_url,
)
from app.ingestion.chunking import (
    ChunkingConfig,
    PageSpan,
    chunk_documents,
    compute_page_spans,
)
from app.ingestion.cleaning.html_title import extract_html_title
from app.ingestion.cleaning.markdown import clean_documents
from app.ingestion.parsers.base import SourceInput
from app.ingestion.parsers.docling_parser import (
    PAGE_STATS_METADATA_KEY,
    PAGE_TEXTS_METADATA_KEY,
)
from app.ingestion.parsers.errors import (
    EmptyContent,
    IngestionError,
    InvalidInput,
    InvalidURL,
    NeedsOCR,
    ParseError,
)
from app.ingestion.parsers.guards import FetchedResource, fetch_url, read_local_file
from app.ingestion.parsers.registry import detect_file_type_for_url, get_parser
from app.ingestion.quality import (
    PageStats,
    QualityError,
    QualityPolicy,
    QualityReport,
    assess_quality,
    enforce_quality,
)


@dataclass(frozen=True)
class IngestionResult:
    """Cleaned documents, their read-only quality report and page spans."""

    documents: list[Document]
    quality: QualityReport
    page_spans: tuple[PageSpan, ...] = ()


@dataclass(frozen=True)
class _LoadedSource:
    documents: list[Document]
    file_type: FileType
    page_stats: PageStats | None
    page_texts: tuple[tuple[int, str], ...]


def _parse_and_clean(
    local_path: Path,
    *,
    file_type: FileType,
    source: str,
    file_name: str,
    settings: Settings,
    fallback_title: str | None = None,
) -> tuple[list[Document], PageStats | None, tuple[tuple[int, str], ...]]:
    parser = get_parser(file_type, settings=settings)
    try:
        raw_documents = parser.parse(local_path)
    except ParseError as exc:
        # The parser only sees the private temp copy; surface the original name.
        if local_path.name in exc.message:
            raise type(exc)(exc.message.replace(local_path.name, file_name)) from exc
        raise
    page_stats: PageStats | None = None
    page_texts: tuple[tuple[int, str], ...] = ()
    for raw_document in raw_documents:
        stats = raw_document.metadata.pop(PAGE_STATS_METADATA_KEY, None)
        if isinstance(stats, PageStats):
            page_stats = stats
        texts = raw_document.metadata.pop(PAGE_TEXTS_METADATA_KEY, None)
        if isinstance(texts, tuple) and texts:
            page_texts = texts
    documents = clean_documents(
        raw_documents,
        source=source,
        file_name=file_name,
        file_type=file_type,
        fallback_title=fallback_title,
    )
    if documents:
        return documents, page_stats, page_texts
    if file_type != "pdf":
        raise EmptyContent(f"no usable content extracted from {file_name!r}")
    if settings.docling_ocr_enabled:
        raise EmptyContent(f"PDF {file_name!r} contains no extractable text even with OCR enabled")
    raise NeedsOCR(
        f"PDF {file_name!r} contains no extractable text (scanned/image-only?); OCR is disabled"
    )


def _parse_bytes(
    data: bytes, *, file_type: FileType, source: str, file_name: str, settings: Settings
) -> tuple[list[Document], PageStats | None, tuple[tuple[int, str], ...]]:
    """Write ``data`` to a private temp file with the canonical extension and parse it."""
    fallback_title = extract_html_title(data) if file_type == "html" else None
    fd, tmp_name = tempfile.mkstemp(prefix="polyrag_", suffix=canonical_extension(file_type))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        return _parse_and_clean(
            tmp_path,
            file_type=file_type,
            source=source,
            file_name=file_name,
            settings=settings,
            fallback_title=fallback_title,
        )
    finally:
        tmp_path.unlink(missing_ok=True)


def _load_local_file(path: Path, settings: Settings) -> _LoadedSource:
    local = read_local_file(path, settings)
    if not local.data:
        raise EmptyContent(f"file is empty: {path}")
    documents, page_stats, page_texts = _parse_bytes(
        local.data,
        file_type=local.file_type,
        source=str(path),
        file_name=path.name,
        settings=settings,
    )
    return _LoadedSource(
        documents=documents,
        file_type=local.file_type,
        page_stats=page_stats,
        page_texts=page_texts,
    )


def _load_url(url: str, settings: Settings) -> _LoadedSource:
    fetched: FetchedResource = fetch_url(url, settings)
    if not fetched.data:
        raise EmptyContent(f"downloaded body is empty for {url}")
    file_type = detect_file_type_for_url(
        fetched.final_url,
        fetched.content_type,
        fetched.data,
        settings.allowed_extensions,
    )
    file_name = fetched.file_name
    if file_name == DEFAULT_DOWNLOAD_NAME:
        file_name = f"{DEFAULT_DOWNLOAD_NAME}{canonical_extension(file_type)}"
    documents, page_stats, page_texts = _parse_bytes(
        fetched.data,
        file_type=file_type,
        source=url,
        file_name=file_name,
        settings=settings,
    )
    return _LoadedSource(
        documents=documents,
        file_type=file_type,
        page_stats=page_stats,
        page_texts=page_texts,
    )


def load_source_report(source: SourceInput, settings: Settings | None = None) -> IngestionResult:
    """Load a local file or URL into cleaned documents, a quality report and page spans.

    ``page_spans`` maps Docling pages onto the cleaned markdown of the first
    document when per-page exports reproduce it exactly; otherwise it is empty.
    The quality gate is not applied here: callers decide with
    :func:`app.ingestion.quality.enforce_quality` (or use :func:`load_source`).
    """
    settings = settings or get_settings()
    if source.kind == "file":
        if source.path is None:
            raise InvalidInput("file source is missing a path")
        loaded = _load_local_file(source.path, settings)
    else:
        if source.url is None:
            raise InvalidURL("URL source is missing a URL")
        loaded = _load_url(source.url, settings)
    report = assess_quality(
        loaded.documents,
        file_type=loaded.file_type,
        page_stats=loaded.page_stats,
        ocr_enabled=settings.docling_ocr_enabled,
    )
    page_spans = (
        compute_page_spans(loaded.documents[0].page_content, loaded.page_texts)
        if loaded.documents
        else ()
    )
    return IngestionResult(documents=loaded.documents, quality=report, page_spans=page_spans)


def load_source(source: SourceInput, settings: Settings | None = None) -> list[Document]:
    """Load a local file or URL into cleaned markdown documents.

    Applies the default quality gate: ``fail`` reports raise :class:`QualityError`
    while warnings pass and remain available via :func:`load_source_report`.
    """
    result = load_source_report(source, settings)
    enforce_quality(result.quality, QualityPolicy.DEFAULT)
    return result.documents


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid float value: {value!r}") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return number


def _add_source_arguments(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("source", help="Local file path or http(s) URL")
    subparser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON")
    subparser.add_argument(
        "--max-bytes", type=_positive_int, default=None, help="Override byte cap"
    )
    subparser.add_argument(
        "--timeout", type=_positive_float, default=None, help="URL timeout in seconds"
    )
    subparser.add_argument(
        "--allow-private", action="store_true", help="Allow URLs resolving to private IPs"
    )
    subparser.add_argument(
        "--strict-quality",
        action="store_true",
        help="Treat quality warnings as failures (quality policy: strict)",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion.pipeline",
        description="PolyRAG ingestion: parse a file or URL into cleaned markdown or chunks.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    load = subparsers.add_parser("load", help="Load a source and print the documents")
    _add_source_arguments(load)
    chunk = subparsers.add_parser(
        "chunk", help="Load a source and print its structure-aware chunks"
    )
    _add_source_arguments(chunk)
    chunk.add_argument(
        "--document-id",
        default=None,
        help="Document UUID stored in chunk metadata (optional; set by the worker in production)",
    )
    chunk.add_argument(
        "--workspace-id",
        default=None,
        help="Workspace UUID stored in chunk metadata (optional; set by the worker in production)",
    )
    return parser


def _settings_from_args(args: argparse.Namespace) -> Settings:
    overrides: dict[str, object] = {}
    if args.max_bytes is not None:
        overrides["max_file_bytes"] = args.max_bytes
        overrides["url_max_bytes"] = args.max_bytes
    if args.timeout is not None:
        overrides["url_timeout_seconds"] = args.timeout
    if args.allow_private:
        overrides["url_allow_private"] = True
    return Settings(**overrides)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass


def _format_validation_error(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    )


def _format_quality_summary(report: QualityReport) -> str:
    languages = "+".join(report.language) or "unknown"
    parts = [
        f"status={report.status.value}",
        f"score={report.quality_score:.2f}",
        f"language={languages}",
    ]
    if report.warnings:
        parts.append("warnings=" + ",".join(code.value for code in report.warnings))
    return "quality: " + " | ".join(parts)


def _print_documents(result: IngestionResult) -> None:
    print(f"documents: {len(result.documents)}")
    print(_format_quality_summary(result.quality))
    for index, doc in enumerate(result.documents, start=1):
        print(f"\n--- document {index}/{len(result.documents)} ---")
        for key, value in doc.metadata.items():
            print(f"{key}: {value}")
        print("--- content ---")
        print(doc.page_content)


def _print_chunks(chunks: list[Document], report: QualityReport) -> None:
    print(f"chunks: {len(chunks)}")
    print(_format_quality_summary(report))
    for index, chunk in enumerate(chunks, start=1):
        print(f"\n--- chunk {index}/{len(chunks)} ---")
        for key, value in chunk.metadata.items():
            print(f"{key}: {value}")
        print("--- content ---")
        print(chunk.page_content)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    _configure_stdio()

    raw_source: str = args.source
    if is_http_url(raw_source):
        raw_source = raw_source.strip()
    chunks: list[Document] | None = None
    try:
        settings = _settings_from_args(args)
        if is_http_url(raw_source):
            source = SourceInput.from_url(raw_source)
        else:
            source = SourceInput.from_path(raw_source)
        result = load_source_report(source, settings)
        if args.command == "chunk":
            chunks = chunk_documents(
                result.documents,
                page_spans=result.page_spans,
                config=ChunkingConfig.from_settings(settings),
                document_id=args.document_id,
                workspace_id=args.workspace_id,
            )
    except IngestionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValidationError as exc:
        print(f"error: invalid settings: {_format_validation_error(exc)}", file=sys.stderr)
        return 1

    if chunks is not None:
        if args.as_json:
            payload = {
                "chunks": [
                    {"page_content": chunk.page_content, "metadata": chunk.metadata}
                    for chunk in chunks
                ],
                "quality": result.quality.model_dump(mode="json"),
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_chunks(chunks, result.quality)
    elif args.as_json:
        payload = {
            "documents": [
                {"page_content": doc.page_content, "metadata": doc.metadata}
                for doc in result.documents
            ],
            "quality": result.quality.model_dump(mode="json"),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_documents(result)

    policy = QualityPolicy.STRICT if args.strict_quality else QualityPolicy.DEFAULT
    try:
        enforce_quality(result.quality, policy)
    except QualityError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
