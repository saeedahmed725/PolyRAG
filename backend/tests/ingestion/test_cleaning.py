from __future__ import annotations

from langchain_core.documents import Document

from app.ingestion.cleaning.markdown import clean_documents, extract_title, normalize_markdown


def test_normalize_line_endings_and_trailing_whitespace() -> None:
    raw = "  \r\n# Title  \r\n\r\n\r\n\r\nLine with spaces \t\r\n\r\n"
    assert normalize_markdown(raw) == "# Title\n\nLine with spaces"


def test_normalize_collapses_blank_runs_outside_code_fences() -> None:
    raw = "intro\n\n\n\n\npara two\n\n\n"
    assert normalize_markdown(raw) == "intro\n\npara two"


def test_normalize_preserves_blank_lines_and_spaces_inside_code_fences() -> None:
    raw = "intro\n\n\n\n```python\nx = 1  \n\n\n\ny = 2\n```\n\n\n\nend"
    expected = "intro\n\n```python\nx = 1  \n\n\n\ny = 2\n```\n\nend"
    assert normalize_markdown(raw) == expected


def test_normalize_keeps_tilde_fences() -> None:
    raw = "~~~\n\n\nline\n~~~"
    assert normalize_markdown(raw) == "~~~\n\n\nline\n~~~"


def test_normalize_plain_newlines() -> None:
    assert normalize_markdown("a\n\nb") == "a\n\nb"
    assert normalize_markdown("") == ""
    assert normalize_markdown("   \n\t\n") == ""


def test_extract_title_prefers_first_h1() -> None:
    md = "intro\n\n## Section\n\n# Main Title #\n\n## Sub"
    assert extract_title(md) == "Main Title"


def test_extract_title_falls_back_to_first_heading() -> None:
    assert extract_title("## Only heading\n\n### Sub") == "Only heading"
    assert extract_title("### Third-level title") == "Third-level title"


def test_extract_title_none_when_no_heading() -> None:
    assert extract_title("just paragraph text\n\n| a | b |\n|---|---|\n| 1 | 2 |") is None


def test_extract_title_ignores_headings_inside_code_fences() -> None:
    md = "```\n# not a title\n```\n\n## Real title"
    assert extract_title(md) == "Real title"


def test_extract_title_keeps_hash_that_is_part_of_title() -> None:
    assert extract_title("# What is C#") == "What is C#"
    assert extract_title("# Title ###") == "Title"
    assert extract_title("## Subtitle #") == "Subtitle"


def test_extract_title_ignores_headings_inside_longer_fence() -> None:
    md = "````md\n```\n# not a title\n```\n````\n\n# Real title"
    assert extract_title(md) == "Real title"


def test_normalize_fence_closing_requires_same_char_and_at_least_length() -> None:
    raw = "````md\n```\n\n\nstill code\n~~~\n````\n\n\nend"
    expected = "````md\n```\n\n\nstill code\n~~~\n````\n\nend"
    assert normalize_markdown(raw) == expected


def test_normalize_fence_closing_with_info_string_does_not_close() -> None:
    raw = "```\ncode\n```py\n\n\nmore\n```\n\n\nend"
    expected = "```\ncode\n```py\n\n\nmore\n```\n\nend"
    assert normalize_markdown(raw) == expected


def test_clean_documents_normalizes_and_sets_metadata_contract() -> None:
    docs = [
        Document(page_content="   \n\n  "),
        Document(page_content="\r\n# My Title  \r\n\r\n\r\nBody line \r\n"),
    ]
    cleaned = clean_documents(docs, source="/tmp/a.md", file_name="a.md", file_type="md")
    assert len(cleaned) == 1
    doc = cleaned[0]
    assert doc.page_content == "# My Title\n\nBody line"
    assert doc.metadata == {
        "source": "/tmp/a.md",
        "file_name": "a.md",
        "file_type": "md",
        "title": "My Title",
    }


def test_clean_documents_title_found_in_later_document_and_none_when_missing() -> None:
    docs = [Document(page_content="| a | b |\n|---|---|\n| 1 | 2 |")]
    cleaned = clean_documents(docs, source="s", file_name="f.csv", file_type="csv")
    assert cleaned[0].metadata["title"] is None

    docs = [
        Document(page_content="no heading here"),
        Document(page_content="# Title on second doc\n\ntext"),
    ]
    cleaned = clean_documents(docs, source="s", file_name="f.pdf", file_type="pdf")
    assert [d.metadata["title"] for d in cleaned] == ["Title on second doc", "Title on second doc"]


def test_clean_documents_returns_empty_when_all_documents_are_blank() -> None:
    docs = [Document(page_content=""), Document(page_content=" \n\t\n")]
    cleaned = clean_documents(docs, source="s", file_name="f.md", file_type="md")
    assert cleaned == []


def test_clean_documents_metadata_dicts_are_independent() -> None:
    docs = [Document(page_content="# Title\n\nbody")]
    cleaned = clean_documents(docs, source="s", file_name="f.md", file_type="md")
    cleaned[0].metadata["title"] = "changed"
    assert cleaned[0].metadata["title"] == "changed"


def test_clean_documents_uses_fallback_title_when_no_heading() -> None:
    docs = [Document(page_content="just body text")]
    cleaned = clean_documents(
        docs, source="s", file_name="f.html", file_type="html", fallback_title="HTML Title"
    )
    assert cleaned[0].metadata["title"] == "HTML Title"


def test_clean_documents_heading_wins_over_fallback_title() -> None:
    docs = [Document(page_content="## Heading title\n\nbody")]
    cleaned = clean_documents(
        docs, source="s", file_name="f.html", file_type="html", fallback_title="HTML Title"
    )
    assert cleaned[0].metadata["title"] == "Heading title"


def test_clean_documents_fallback_title_defaults_to_none() -> None:
    docs = [Document(page_content="just body text")]
    cleaned = clean_documents(docs, source="s", file_name="f.md", file_type="md")
    assert cleaned[0].metadata["title"] is None
