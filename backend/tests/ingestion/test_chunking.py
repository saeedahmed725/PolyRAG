from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from app.core.config import Settings
from app.ingestion.chunking import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    CONTENT_TOKEN_BUDGET,
    DEFAULT_CHUNKING_CONFIG,
    DOC_MAX_LEN,
    EMBEDDING_VERSION,
    HEADERS_TO_SPLIT_ON,
    MODEL_ID,
    MODEL_REVISION,
    SPECIAL_OVERHEAD,
    ChunkingConfig,
    MappingError,
    PageSpan,
    chunk_document,
    chunk_documents,
    compute_page_spans,
    count_tokens,
    get_tokenizer,
    pages_for_range,
    split_with_offsets,
)
from app.ingestion.parsers.base import SourceInput
from app.ingestion.pipeline import load_source_report

# Synthetic documents with the exact definitions validated in
# evaluation/reports/chunking_structure_validation_report.md.
PARA = (
    "هذا نص عربي طويل للاختبار يتكرر فيه الحديث عن الاسترجاع الهجين والتقطيع الذكي للمستندات. "
) * 15
SMALL_TABLE = "| id | name | description |\n|----|------|-------------|\n" + "\n".join(
    f"| {i} | عنصر رقم {i} | Row description number {i} with EXTRA_WORDS_FOR_SIZE |"
    for i in range(1, 11)
)
MIXED_TEXT = f"# عنوان\n\n{PARA}\n\n{SMALL_TABLE}\n\n{PARA}"

BIG_HEADER = "| id | name | description |\n|----|------|-------------|"
BIG_TABLE = (
    BIG_HEADER
    + "\n"
    + "\n".join(
        f"| {i} | عنصر تجريبي رقم {i} | English description for synthetic table row "
        f"number {i} with MARKER_ROW_{i:02d} |"
        for i in range(1, 31)
    )
)
BIG_TEXT = f"# جدول كبير\n\nمقدمة قصيرة قبل الجدول.\n\n{BIG_TABLE}\n\nنص ختامي بعد الجدول."

HUGE_CELL = "هذا محتوى خلية طويل جدا " * 120
HUGE_ROW = f"| 1 | {HUGE_CELL} | x |"
HUGE_HEADER = "| id | desc | flag |\n|----|------|------|"
HUGE_TEXT = f"# جدول بخلية ضخمة\n\n{HUGE_HEADER}\n{HUGE_ROW}\n| 2 | ok | y |"

FENCE_TEXT = (
    "# كود\n\n"
    + "نص عربي طويل يتكرر للاختبار. " * 90
    + "\n\n```\n| not | a table |\n|------|------|\n| 1 | 2 |\n```\n\n"
    + "نص بعد الكود. " * 20
)


def make_doc(text: str, **metadata: object) -> Document:
    base: dict[str, object] = {
        "source": "synthetic",
        "file_name": "synthetic.md",
        "file_type": "md",
        "title": None,
    }
    base.update(metadata)
    return Document(page_content=text, metadata=base)


def row_ids(chunk_text: str) -> list[int]:
    ids: list[int] = []
    for line in chunk_text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        first_cell = line.strip().strip("|").split("|")[0].strip()
        if first_cell.isdigit():
            ids.append(int(first_cell))
    return ids


DOC_ID = "11111111-1111-4111-8111-111111111111"
WORKSPACE_ID = "22222222-2222-4222-8222-222222222222"
CHUNK_METADATA_KEYS = [
    "chunk_id",
    "document_id",
    "workspace_id",
    "chunk_index",
    "text",
    "page_start",
    "page_end",
    "section",
    "language",
    "file_name",
    "embedding_version",
]


# ---------------------------------------------------------------------------
# Token budget contract and chunking configuration
# ---------------------------------------------------------------------------
def test_token_budget_constants_match_validated_contract() -> None:
    assert MODEL_ID == "BAAI/bge-m3"
    assert MODEL_REVISION == "5617a9f61b028005a4858fdac845db406aefb181"
    assert EMBEDDING_VERSION == "bge-m3-v1"
    assert CHUNK_SIZE == 600
    assert CHUNK_OVERLAP == 100
    assert DOC_MAX_LEN == 1024
    assert SPECIAL_OVERHEAD == 2
    assert CONTENT_TOKEN_BUDGET == 1022
    assert HEADERS_TO_SPLIT_ON == [("#", "h1"), ("##", "h2"), ("###", "h3")]
    assert DEFAULT_CHUNKING_CONFIG == ChunkingConfig(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        doc_max_len=DOC_MAX_LEN,
        special_overhead=SPECIAL_OVERHEAD,
    )
    assert DEFAULT_CHUNKING_CONFIG.content_token_budget == 1022


def test_chunking_config_from_settings_preserves_defaults_and_accepts_overrides() -> None:
    defaults = Settings()
    assert ChunkingConfig.from_settings(defaults) == DEFAULT_CHUNKING_CONFIG

    custom = Settings(chunk_size=700, chunk_overlap=120, doc_max_len=2048, special_overhead=4)
    config = ChunkingConfig.from_settings(custom)
    assert config == ChunkingConfig(
        chunk_size=700,
        chunk_overlap=120,
        doc_max_len=2048,
        special_overhead=4,
    )
    assert config.content_token_budget == 2044


def test_chunking_config_rejects_invalid_limits() -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size=0)
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size=100, chunk_overlap=100)
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size=100, chunk_overlap=-1)
    with pytest.raises(ValueError):
        ChunkingConfig(doc_max_len=10, special_overhead=10)


def test_count_tokens_uses_pinned_tokenizer_without_special_tokens() -> None:
    assert count_tokens("") == 0
    tokenizer = get_tokenizer()
    assert get_tokenizer() is tokenizer
    text = "hello PolyRAG"
    assert count_tokens(text) == len(tokenizer.encode(text, add_special_tokens=False))
    assert (
        len(tokenizer.encode(text, add_special_tokens=True)) - count_tokens(text)
        == SPECIAL_OVERHEAD
    )


# ---------------------------------------------------------------------------
# Page spans
# ---------------------------------------------------------------------------
def test_compute_page_spans_maps_pages_after_normalization() -> None:
    page_one = "Page one  \n\n\n"
    page_two = "Page two\r\n"
    text = "Page one\n\nPage two"
    spans = compute_page_spans(text, [(1, page_one), (2, page_two)])
    assert spans == (PageSpan(1, 0, 8), PageSpan(2, 10, 18))
    for span in spans:
        assert text[span.start_index : span.end_index] in {"Page one", "Page two"}


def test_compute_page_spans_skips_empty_pages() -> None:
    spans = compute_page_spans("A\n\nB", [(1, "A"), (2, "   "), (3, "B")])
    assert spans == (PageSpan(1, 0, 1), PageSpan(3, 3, 4))


def test_compute_page_spans_returns_empty_when_alignment_fails() -> None:
    assert compute_page_spans("different", [(1, "one"), (2, "two")]) == ()
    assert compute_page_spans("one", []) == ()
    assert compute_page_spans("", None) == ()


def test_pages_for_range_returns_first_and_last_overlapping_pages() -> None:
    spans = (PageSpan(1, 0, 10), PageSpan(2, 12, 22), PageSpan(3, 24, 30))
    assert pages_for_range(0, 5, spans) == (1, 1)
    assert pages_for_range(5, 15, spans) == (1, 2)
    assert pages_for_range(8, 28, spans) == (1, 3)
    assert pages_for_range(11, 12, spans) == (None, None)
    assert pages_for_range(0, 5, ()) == (None, None)


# ---------------------------------------------------------------------------
# Fixtures: metadata contract, absolute offset behavior, page assignment
# ---------------------------------------------------------------------------
def test_chunk_document_metadata_contract_and_absolute_offsets(fixtures_dir: Path) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "sample.md"))
    text = result.documents[0].page_content
    chunks = chunk_documents(
        result.documents,
        page_spans=result.page_spans,
        document_id=DOC_ID,
        workspace_id=WORKSPACE_ID,
    )

    assert len(chunks) == 2
    h1 = next(line[2:].strip() for line in text.splitlines() if line.startswith("# "))
    h2 = next(line[3:].strip() for line in text.splitlines() if line.startswith("## "))
    seen_chunk_ids: set[str] = set()
    for index, chunk in enumerate(chunks):
        metadata = chunk.metadata
        assert list(metadata) == CHUNK_METADATA_KEYS
        assert UUID(metadata["chunk_id"])
        assert metadata["chunk_id"] not in seen_chunk_ids
        seen_chunk_ids.add(metadata["chunk_id"])
        assert metadata["document_id"] == DOC_ID
        assert metadata["workspace_id"] == WORKSPACE_ID
        assert metadata["chunk_index"] == index
        assert metadata["text"] == chunk.page_content
        assert metadata["page_start"] is None
        assert metadata["page_end"] is None
        assert metadata["language"] in {"ar", "en"}
        assert metadata["file_name"] == "sample.md"
        assert metadata["embedding_version"] == EMBEDDING_VERSION
        assert count_tokens(chunk.page_content) <= CHUNK_SIZE
        lines = [line.strip() for line in chunk.page_content.splitlines() if line.strip()]
        assert text.find(lines[0]) != -1
        assert text.find(lines[-1]) != -1

    assert chunks[0].metadata["section"] == h1
    assert chunks[1].metadata["section"] == f"{h1} > {h2}"
    lines0 = [line.strip() for line in chunks[0].page_content.splitlines() if line.strip()]
    lines1 = [line.strip() for line in chunks[1].page_content.splitlines() if line.strip()]
    assert text.find(lines1[0]) > text.find(lines0[0])


def test_chunk_metadata_ids_default_none_and_chunk_ids_are_unique() -> None:
    chunks = chunk_document(make_doc("Plain English paragraph."), token_counter=len)
    assert len(chunks) == 1
    metadata = chunks[0].metadata
    assert list(metadata) == CHUNK_METADATA_KEYS
    assert metadata["document_id"] is None
    assert metadata["workspace_id"] is None
    assert metadata["section"] is None
    assert metadata["language"] == "en"
    assert UUID(metadata["chunk_id"])
    assert metadata["file_name"] == "synthetic.md"


def test_chunk_document_accepts_uuid_objects_for_ids() -> None:
    document_id = UUID(DOC_ID)
    workspace_id = UUID(WORKSPACE_ID)
    chunks = chunk_document(
        make_doc("Plain English paragraph."),
        token_counter=len,
        document_id=document_id,
        workspace_id=workspace_id,
    )
    assert chunks[0].metadata["document_id"] == DOC_ID
    assert chunks[0].metadata["workspace_id"] == WORKSPACE_ID


def test_custom_chunking_config_controls_split_size() -> None:
    text = " ".join(f"word{i}" for i in range(60))
    config = ChunkingConfig(chunk_size=40, chunk_overlap=10, doc_max_len=64, special_overhead=2)
    chunks = chunk_document(make_doc(text), token_counter=len, config=config)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.page_content) <= 40
        assert chunk.metadata["text"] == chunk.page_content
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_multipage_pdf_page_spans_are_absolute_and_assigned_to_chunks(
    fixtures_dir: Path,
) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "multipage.pdf"))
    assert result.page_spans == (
        PageSpan(1, 0, 113),
        PageSpan(2, 115, 231),
        PageSpan(3, 233, 290),
    )
    text = result.documents[0].page_content
    for span in result.page_spans:
        assert text[span.start_index : span.end_index].strip()
    assert text[113:115] == "\n\n"
    assert text[231:233] == "\n\n"

    chunks = chunk_documents(result.documents, page_spans=result.page_spans)
    page_ranges = [(c.metadata["page_start"], c.metadata["page_end"]) for c in chunks]
    assert page_ranges == [(1, 1), (2, 3)]


def test_non_paged_fixture_has_no_page_spans_and_chunks_have_none_pages(
    fixtures_dir: Path,
) -> None:
    result = load_source_report(SourceInput.from_path(fixtures_dir / "sample.md"))
    assert result.page_spans == ()
    chunks = chunk_documents(result.documents, page_spans=result.page_spans)
    assert all(c.metadata["page_start"] is None for c in chunks)
    assert all(c.metadata["page_end"] is None for c in chunks)
    # The sidecar never leaks into the cleaned metadata contract.
    assert set(result.documents[0].metadata) == {"source", "file_name", "file_type", "title"}


# ---------------------------------------------------------------------------
# Tables: atomic when small, split by rows when large, oversized-row fallback
# ---------------------------------------------------------------------------
def test_small_table_in_long_section_is_one_atomic_chunk() -> None:
    doc = make_doc(MIXED_TEXT)
    original_metadata = dict(doc.metadata)
    chunks = chunk_document(doc, token_counter=count_tokens)

    assert [count_tokens(c.page_content) for c in chunks] == [375, 290, 375]
    table_chunks = [c for c in chunks if c.page_content == SMALL_TABLE]
    assert len(table_chunks) == 1
    table_chunk = table_chunks[0]
    expected_section = MIXED_TEXT.splitlines()[0][2:]
    assert table_chunk.metadata["section"] == expected_section
    assert MIXED_TEXT.find(SMALL_TABLE) != -1
    prose_chunks = [c for c in chunks if c is not table_chunk]
    assert all("|" not in c.page_content for c in prose_chunks)
    assert all(c.metadata["section"] == expected_section for c in chunks)
    assert [c.metadata["chunk_index"] for c in chunks] == [0, 1, 2]
    # The input document metadata is never mutated by chunking.
    assert doc.metadata == original_metadata


def test_large_table_is_split_by_rows_repeating_header() -> None:
    doc = make_doc(BIG_TEXT)
    chunks = chunk_document(doc, token_counter=count_tokens)

    assert [count_tokens(c.page_content) for c in chunks] == [7, 581, 449, 8]
    table_chunks = [c for c in chunks if c.page_content.startswith(BIG_HEADER)]
    assert len(table_chunks) == 2
    assert all(c.page_content.splitlines()[1] == BIG_HEADER.splitlines()[1] for c in table_chunks)
    covered: list[int] = []
    for chunk in table_chunks:
        covered.extend(row_ids(chunk.page_content))
    assert covered == list(range(1, 31))
    for chunk in table_chunks:
        first_row = chunk.page_content.splitlines()[2]
        last_row = chunk.page_content.splitlines()[-1]
        # Row-split chunks are anchored at real data rows; the repeated header is synthetic.
        assert BIG_TEXT.find(first_row) != -1
        assert BIG_TEXT.find(last_row) != -1
    assert all(count_tokens(c.page_content) <= CHUNK_SIZE for c in chunks)
    expected_section = BIG_TEXT.splitlines()[0][2:]
    assert all(c.metadata["section"] == expected_section for c in chunks)


def test_oversized_single_row_falls_back_to_reduced_budget_splitter() -> None:
    doc = make_doc(HUGE_TEXT)
    chunks = chunk_document(doc, token_counter=count_tokens)

    assert [count_tokens(c.page_content) for c in chunks] == [600, 266, 31]
    for chunk in chunks:
        assert chunk.page_content.startswith(HUGE_HEADER)
        assert count_tokens(chunk.page_content) <= CHUNK_SIZE
        piece = chunk.page_content.split("\n", 2)[2]
        assert HUGE_TEXT.find(piece) != -1
    assert not any(HUGE_ROW in c.page_content for c in chunks)


def test_pipe_lines_inside_fenced_code_are_not_a_table() -> None:
    chunks = chunk_document(make_doc(FENCE_TEXT), token_counter=count_tokens)

    assert [count_tokens(c.page_content) for c in chunks] == [600, 219, 127]
    assert any("```" in chunk.page_content for chunk in chunks)
    assert all(not chunk.page_content.startswith("|") for chunk in chunks)


def test_table_with_oversized_header_falls_back_within_token_ceiling() -> None:
    # Character counter: a 700-char header exceeds CHUNK_SIZE, leaving no row room.
    header = f"| {'x' * 350} | {'y' * 350} |"
    text = f"# Table\n\n{header}\n|---|---|\n| 1 | 2 |"
    chunks = chunk_document(make_doc(text), token_counter=len)

    assert len(chunks) >= 2
    for chunk in chunks:
        assert len(chunk.page_content) <= CHUNK_SIZE
        assert chunk.metadata["text"] == chunk.page_content


# ---------------------------------------------------------------------------
# Section boundaries and heading behavior
# ---------------------------------------------------------------------------
def test_preamble_and_heading_only_sections_map_to_absolute_offsets() -> None:
    text = "Intro paragraph.\n\n# Title\n\n## Subtitle\n\n### Detail\n\nDetail body."
    chunks = chunk_document(make_doc(text), token_counter=len)

    assert [c.page_content for c in chunks] == ["Intro paragraph.", "Detail body."]
    assert chunks[0].metadata["section"] is None
    # The heading-only h2 section has no chunk of its own but stays in the section path.
    assert chunks[1].metadata["section"] == "Title > Subtitle > Detail"


def test_duplicate_consecutive_headings_merge_and_keep_absolute_range() -> None:
    text = "# Same\n\nFirst\n\n# Same\n\nSecond"
    chunks = chunk_document(make_doc(text), token_counter=len)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.page_content == "First  \nSecond"
    assert chunk.metadata["section"] == "Same"


def test_short_sections_match_standard_markdown_chain() -> None:
    text = "# Title\n\nFirst paragraph.\n\n## Section\n\nSecond paragraph.\n\n- one\n- two"
    chunks = chunk_document(make_doc(text), token_counter=len)

    headers = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON, strip_headers=True
    )
    size = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP, length_function=len
    )
    expected = [
        piece
        for section in headers.split_text(text)
        for piece in size.split_text(section.page_content)
    ]
    assert [chunk.page_content for chunk in chunks] == expected


# ---------------------------------------------------------------------------
# Multiple documents, provenance, and error handling
# ---------------------------------------------------------------------------
def test_chunk_documents_applies_page_spans_only_to_first_document() -> None:
    first = make_doc("First doc", file_name="a.md")
    second = make_doc("Second doc", file_name="b.md")
    spans = (PageSpan(1, 0, len(first.page_content)),)
    chunks = chunk_documents(
        [first, second],
        page_spans=spans,
        token_counter=len,
        document_id=DOC_ID,
        workspace_id=WORKSPACE_ID,
    )

    assert [c.metadata["file_name"] for c in chunks] == ["a.md", "b.md"]
    assert [c.metadata["chunk_index"] for c in chunks] == [0, 0]
    assert [c.metadata["document_id"] for c in chunks] == [DOC_ID, DOC_ID]
    assert [c.metadata["workspace_id"] for c in chunks] == [WORKSPACE_ID, WORKSPACE_ID]
    assert (chunks[0].metadata["page_start"], chunks[0].metadata["page_end"]) == (1, 1)
    assert (chunks[1].metadata["page_start"], chunks[1].metadata["page_end"]) == (None, None)


def test_empty_documents_produce_no_chunks() -> None:
    assert chunk_document(make_doc("   \n\t"), token_counter=len) == []
    assert chunk_documents([], token_counter=len) == []


def test_split_with_offsets_returns_exact_character_ranges() -> None:
    text = " ".join(f"word{i}" for i in range(80))
    splitter = RecursiveCharacterTextSplitter(chunk_size=120, chunk_overlap=20, length_function=len)
    pieces = split_with_offsets(splitter, text, len, 20)

    assert len(pieces) >= 2
    for piece, start, end in pieces:
        assert text[start:end] == piece
    assert all(a[1] < b[1] for a, b in pairwise(pieces))


def test_split_with_offsets_raises_mapping_error_for_foreign_chunk() -> None:
    class _ForeignSplitter:
        def split_text(self, text: str) -> list[str]:
            return ["not present in the source"]

    with pytest.raises(MappingError) as exc_info:
        split_with_offsets(_ForeignSplitter(), "some source text", len, 10)  # type: ignore[arg-type]
    assert exc_info.value.code == "chunk_mapping_error"


def test_embedding_prefix_plus_chunk_stays_within_budget() -> None:
    chunks = [
        *chunk_document(make_doc(MIXED_TEXT), token_counter=count_tokens),
        *chunk_document(make_doc(BIG_TEXT), token_counter=count_tokens),
    ]
    totals = [
        count_tokens(c.page_content) + count_tokens(c.metadata["section"] or "") for c in chunks
    ]
    assert max(totals) == 583
    assert max(totals) <= CONTENT_TOKEN_BUDGET


# ---------------------------------------------------------------------------
# Parser page-text sidecar
# ---------------------------------------------------------------------------
def test_extract_page_texts_returns_empty_without_pages() -> None:
    from app.ingestion.parsers.docling_parser import _extract_page_texts

    assert _extract_page_texts(SimpleNamespace(pages={})) == ()
    assert _extract_page_texts(SimpleNamespace(pages=None)) == ()


def test_extract_page_texts_exports_each_page_in_order() -> None:
    from app.ingestion.parsers.docling_parser import _extract_page_texts

    calls: list[tuple[str, int | None]] = []

    class _FakeDoc:
        def __init__(self) -> None:
            self.pages = {3: object(), 1: object(), 2: object()}

        def export_to_markdown(self, *, image_placeholder: str, page_no: int | None) -> str:
            calls.append((image_placeholder, page_no))
            return f"page {page_no}"

    assert _extract_page_texts(_FakeDoc()) == (
        (1, "page 1"),
        (2, "page 2"),
        (3, "page 3"),
    )
    assert calls == [("", 1), ("", 2), ("", 3)]
