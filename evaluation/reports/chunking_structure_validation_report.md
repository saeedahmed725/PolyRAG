# Structure-Aware Chunking & Page Spans — Results & Decisions

Reference notebook: `chunking_structure_validation.ipynb` (same directory).
Token-budget contract: `chunking_token_budget_validation_report.md`.

## Executive Summary

- **Final run (local `.venv` on all repo fixtures + synthetic edge cases):** `PASS=29 | FAIL=0 | SKIPPED=0 | INFO=0`.
- **Key findings:**
  1. **Aligned `PageSpan` without guessing:** Per-page Docling Markdown exports reproduce cleaned PDF text exactly (joined with `"\n\n"`). When they diverge, `page_spans` is left empty rather than guessing page numbers.
  2. **Standard splitter chains break tables:** Inside long sections, `RecursiveCharacterTextSplitter` splits small tables and drops headers from oversized tables. Our block-aware chunker keeps tables `<= 600` tokens atomic and splits larger tables by row with repeated headers.
  3. **Absolute offsets via line-mapping:** `MarkdownHeaderTextSplitter` strips and reformats lines (`9/18` sections are not verbatim slices). A forward line-map translates section-relative pieces back to exact document offsets.
  4. **Generous embedding headroom:** Peak `chunk_tokens + section_prefix_tokens` is **`583` tokens**, leaving **`439` tokens of headroom** below the `1022` content budget.

---

## 1. Run Summary

- **Environment:** Local `backend/.venv` across all committed fixtures (`tests/ingestion/fixtures/`) plus synthetic edge-case documents.
- **Result:** `PASS=29 | FAIL=0 | SKIPPED=0 | INFO=0` — zero uncaught exceptions.
- **Notebook storage:** Stored without cell outputs; this report is the canonical record of measured results.

### Package Versions at Run Time

| Package | Version |
| --- | --- |
| `docling` | `2.159.2` |
| `langchain-docling` | `3.0.0` |
| `langchain-text-splitters` | `1.2.0` |
| `langchain-core` | `1.9.6` |
| `transformers` | `5.27.1` |
| `tokenizers` | `0.23.3` |
| `pypdfium2` | `5.16.0` |

### Tokenizer Identity (Measured at Runtime)

| Field | Value |
| --- | --- |
| `model_id` | `BAAI/bge-m3` |
| `model_revision` | `5617a9f61b028005a4858fdac845db406aefb181` |
| `tokenizer_class` | `XLMRobertaTokenizer` |
| `tokenizer_vocab_size` | `250002` |
| `special_token_overhead` | `2` |
| Loading policy | Local cache first (`local_files_only=True`), download fallback |

---

## 2. Measured Results

### S1 — Per-Page Export vs Full Export (`PageSpan` Basis)

Each page is exported via `dl_doc.export_to_markdown(image_placeholder="", page_no=n)`, passed through `normalize_markdown`, and joined with `"\n\n"`. If the joined output equals the cleaned document exactly, spans are produced; otherwise `()`.

| Fixture | Docling Pages | Aligned Spans | Span Ranges `(page, start, end)` |
| --- | --- | ---: | --- |
| `sample.pdf` | `[1]` | 1 | `[(1, 0, 186)]` |
| `multipage.pdf` | `[1, 2, 3]` | 3 | `[(1, 0, 113), (2, 115, 231), (3, 233, 290)]` |
| `mixed.pdf` | `[1]` | 1 | `[(1, 0, 220)]` |
| `table.pdf` | `[1]` | 1 | `[(1, 0, 233)]` |
| `sample.pptx` | `[1]` | 1 | `[(1, 0, 190)]` |
| `sample.xlsx` | `[1]` | 1 | `[(1, 0, 235)]` |
| `sample.docx` / `.html` / `.md` / `.csv` / `.epub` / `.tex` | `[]` | 0 | `[]` |

- **S1a PASS:** All PDF fixtures align cleanly and generate exact spans.
- **S1b PASS:** `multipage.pdf` spans match each page verbatim with `\n\n` separators (`113→115`, `231→233`).
- **S1c PASS:** `pptx`/`xlsx` expose a single aligned Docling page; other non-PDF formats expose no pages.
- **S1d PASS:** Mismatched per-page exports return `()` (no fabricated page numbers).

### S2 — `MarkdownHeaderTextSplitter` Behavior (`h1`/`h2`/`h3`, `strip_headers=True`)

| Fixture | Sections | Metadata | Section Tokens |
| --- | ---: | --- | --- |
| `sample.pdf` | 1 | `[{'h2': ...}]` | `[44]` |
| `multipage.pdf` | 2 | `h2` ×2 | `[26, 45]` |
| `mixed.pdf` | 1 | `h2` | `[52]` |
| `table.pdf` | 1 | `h2` | `[76]` |
| `sample.docx` | 2 | `h2`, then `h2+h3` | `[18, 53]` |
| `sample.pptx` | 1 | `h1` | `[47]` |
| `sample.xlsx` | 1 | `{}` | `[63]` |
| `sample.html` | 2 | `h1`, then `h1+h2` | `[18, 59]` |
| `sample.md` | 2 | `h1`, then `h1+h2` | `[18, 32]` |
| `sample.csv` | 1 | `{}` | `[85]` |
| `sample.epub` | 2 | `h1`, then `h1+h2` | `[18, 28]` |
| `sample.tex` | 2 | `h2`, then `h2+h3` | `[18, 28]` |

- **S2a PASS:** Parent-child heading hierarchy is preserved in metadata (`h1`/`h2`/`h3`).
- **S2b PASS:** Heading lines are stripped from section text (`18/18` sections).
- **S2c PASS:** **`9/18` sections are not verbatim slices** of the source document because LangChain strips each line, drops blank lines, and joins with `"  \n"`.
- **S2d PASS:** Edge cases confirmed:
  - Preamble before the first heading → metadata `{}`.
  - Empty heading-only section → dropped (1 section instead of 2).
  - Consecutive identical headings → merged into one section (`'a  \nb'`).
  - `#### H4` and `#` inside fenced code blocks → kept as plain prose.
- **S2e PASS:** Heading-less fixtures (`sample.xlsx`, `sample.csv`) → 1 section with `{}` (`section_path=[]`).

### S3 — Standard Chain (`MarkdownHeaderTextSplitter → RecursiveCharacterTextSplitter`)

- **S3a PASS:** 18 chunks across all fixtures, `max=85` tokens `<= 600`, `median=38`.
- **S3b PASS:** `add_start_index=True` after the chain: `local valid = 18/18`, **`global valid = 2/18`** (only heading-less docs).
- **S3c PASS:** `sample.docx` chunk 2 reported `start_index=0` even though its real offset in the document is `110`.

### S4 — Tables: Fixtures vs Failure Modes of the Standard Chain

| Fixture | Data Rows | Tokens |
| --- | ---: | ---: |
| `table.pdf` | 2 | 64 |
| `sample.docx` | 1 | 24 |
| `sample.xlsx` | 2 | 63 |
| `sample.html` | 2 | 33 |
| `sample.csv` | 2 | 85 |

- **S4a PASS:** All 5 fixture tables are `<= 600` tokens (`max=85`), so fixtures alone do not exercise table splitting.
- **S4b PASS (HTML `<caption>` limitation):** Docling exports `<caption>` as a plain prose line before the table with no structural marker linking it to the table. Documented as a known limitation.

Synthetic stress cases (BGE-M3 tokens):

| Input | Tokens |
| --- | ---: |
| `PARA` (repeated Arabic paragraph) | 375 |
| `SMALL_TABLE` (header + 10 rows) | 290 |
| `MIXED_DOC` (heading + `PARA` + `SMALL_TABLE` + `PARA`) | 1,042 |
| `BIG_TABLE` (header + 30 rows) | 1,010 |
| `BIG_DOC` (heading + intro + `BIG_TABLE` + outro) | 1,028 |
| `HUGE_ROW` (single row with huge cell) | 730 |
| `FENCE_DOC` (long prose + fenced code containing `\|` lines) | 849 |

Standard chain output (broken):

| Input | Chunks | Tokens | Table Rows per Chunk | Intact Tables |
| --- | ---: | --- | --- | ---: |
| `MIXED_DOC` | 2 | `[584, 537]` | `[1..7]`, then `[5..10]` (no header) | 0 |
| `BIG_DOC` | 2 | `[588, 536]` | `[1..17]`, then `[15..30]` (no headers) | 0 |
| `HUGE_DOC` | 4 | `[20, 600, 229, 11]` | header alone, then row slices, then row 2 | 0 |

- **S4c PASS:** Even a `290`-token table inside a `1,042`-token section gets split without repeating its header.
- **S4d PASS:** A `1,010`-token table breaks across two header-less chunks.
- **S4e PASS:** A single `730`-token row separates the header completely from its data.

### S5 — Proposed Block-Aware Strategy (Prototype → Production Implementation)

1. Split document into sections with `MarkdownHeaderTextSplitter` (`h1`/`h2`/`h3`, `strip_headers=True`).
2. If section `<= 600` tokens → emit as a single chunk (small tables stay intact automatically).
3. If section `> 600` tokens → segment into `prose` / `table` blocks (`>= 2` consecutive `|` lines outside fenced code):
   - Table `<= 600` tokens → one **atomic** chunk.
   - Table `> 600` tokens → split by data rows, repeating `header + separator` in every chunk.
   - Single row `> 600` tokens → fall back to `RecursiveCharacterTextSplitter` with budget `600 - header_tokens` (overlap `min(100, available // 6)`), header repeated.
4. Compute absolute `start_index` / `end_index` using `split_with_offsets` + forward line-map.

| Case | Chunks | Tokens | Ranges / Spans |
| --- | --- | --- | --- |
| `MIXED_DOC` | 3 (`prose`, `table`, `prose`) | `[375, 290, 375]` | `[(9, 1343), (1346, 2124), (2126, 3460)]` |
| `BIG_DOC` | 4 (`prose`, `table`, `table`, `prose`) | `[7, 581, 449, 8]` | table spans `[(94, 1817), (1818, 3156)]` |
| `HUGE_DOC` | 3 | `[600, 266, 31]` | `[(61, 2366), (1983, 2953), (2954, 2968)]` |
| `FENCE_DOC` | 3 | `[600, 219, 127]` | block kinds = `['prose']` |

- **S5a PASS:** `MIXED_DOC` → 3 chunks; the table stays 100% intact in its own chunk with zero `|` leakage into prose chunks.
- **S5b PASS:** `BIG_DOC` → 2 table chunks (`[581, 449]`), both prefixed with `header + separator`, rows `1..30` covered once in order, spans pointing to data rows.
- **S5c PASS:** `HUGE_DOC` → 3 chunks all starting with the header, `max=600` exact.
- **S5d PASS:** `|` lines inside fenced code are treated as `prose` (not tables) and respect the `600`-token ceiling.

### S6 — Full Fixture Validation (Offsets & Line Coverage)

- **S6a PASS:** All 18 fixture chunks are `<= 600` tokens (`max=85`) and match tokenizer counts.
- **S6b PASS:** `18/18` offset ranges valid (first line, last line, and monotonic order).
- **S6c PASS:** `44/44` non-heading lines covered inside at least one chunk span.
- **S6d PASS:** On small fixtures (all sections `<= 600`), output text matches the standard chain verbatim (`18/18`).

### S7 — `page_start` / `page_end` Alignment

| Fixture | Pages | Chunk Page Ranges |
| --- | --- | --- |
| `sample.pdf` | `[1]` | `[(1, 1)]` |
| `multipage.pdf` | `[1, 2, 3]` | `[(1, 1), (2, 3)]` |
| `mixed.pdf` | `[1]` | `[(1, 1)]` |
| `table.pdf` | `[1]` | `[(1, 1)]` |
| `sample.pptx` | `[1]` | `[(1, 1)]` |
| `sample.xlsx` | `[1]` | `[(1, 1)]` |
| `sample.docx` / `.html` / `.md` / `.csv` / `.epub` / `.tex` | `[]` | `None` |

- **S7a PASS:** `multipage.pdf` assigns `(1, 1)` to chunk 1 and `(2, 3)` to chunk 2 (which spans page 2 and heading-less page 3).
- **S7b PASS:** Single-page PDFs map to `(1, 1)`.
- **S7c PASS:** Formats without Docling pages return `None` (never guessed).

### S8 — Embedding Token Budget Headroom

Top 5 `chunk_tokens + prefix_tokens` (`prefix = " > ".join(section_path)`):

| Case | Chunk Tokens | Prefix Tokens | Total Tokens |
| --- | ---: | ---: | ---: |
| `synthetic_big_table` | 581 | 2 | **583** |
| `synthetic_big_table` | 449 | 2 | 451 |
| `sample.csv` | 85 | 0 | 85 |
| `table.pdf` | 76 | 3 | 79 |
| `sample.html` | 59 | 10 | 69 |

- **S8a PASS:** Maximum total is **`583 <= 1022`** (`1024 - 2`), leaving **`439` tokens of headroom**.

---

## 3. Decisions & Supporting Evidence

| Decision | Evidence / Basis | Decision Type |
| --- | --- | --- |
| Build `PageSpan` from normalized per-page exports joined by `"\n\n"`; return `()` on mismatch | S1a–S1d | Measured |
| Carry per-page exports as a parser sidecar (`_polyrag_page_texts`) popped before cleaning | S1a–S1d + metadata contract | Design |
| Derive `section_path` from `h1`/`h2`/`h3` metadata | S2a, S2e | Measured |
| Require a forward line-map for absolute offsets | S2c (`9/18` non-verbatim sections) | Measured |
| Do **not** use `add_start_index=True`; use `split_with_offsets` + line-map | S3b (`2/18` global valid), S3c, C3d | Measured |
| Emit sections `<= 600` tokens as a single chunk | S6d, S5a | Measured |
| Segment sections `> 600` into `prose` / `table` blocks outside fenced code | S5a, S5d | Measured |
| Atomic tables (`<= 600`), row-split with repeated header (`> 600`), reduced-budget fallback for huge rows | S4c–S4e vs S5a–S5c | Measured |
| Point row-split table chunk offsets at data rows (repeated header is synthetic context) | S5b | Measured |
| Compute `page_start`/`page_end` from overlapping `PageSpan` ranges (`None` if unaligned) | S7a–S7c | Measured |
| Leave HTML `<caption>` unlinked from tables | S4b (Docling exports it as plain prose) | Known Limitation |

---

## 4. Known Limitations

- **HTML `<caption>`:** Exported as plain prose before the table and cannot be reliably linked from Markdown (S4b).
- **Consecutive identical headings:** Merged into one section by `MarkdownHeaderTextSplitter` (S2d).
- **Empty heading-only sections:** Dropped by `MarkdownHeaderTextSplitter` (S2d).
- **`####` and deeper / headings inside code fences:** Remain plain prose (S2d).
- **Single row `> 600` tokens:** Falls back to the recursive splitter, so a very wide cell may be split mid-cell (header repeated) (S4e/S5c).
- **Non-PDF / unaligned `page_start`/`page_end`:** `None` whenever Docling provides no pages or per-page exports diverge from cleaned Markdown (S1d/S7c).
- **Fixture size:** Committed fixtures are small (max `85` tokens/chunk); long-section and table-splitting behavior is validated on synthetic inputs (S4/S5).

---

## 5. Follow-Up Items (Outside Chunking Scope)

- Build a larger real-world Arabic PDF corpus to calibrate quality-check thresholds.
- Evaluate alternative `CHUNK_SIZE` / `CHUNK_OVERLAP` values and sentence-level overlap strategies.
- Link table captions directly inside a custom parser/export step if needed.
