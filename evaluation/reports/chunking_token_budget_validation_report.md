# Token Budget Validation — Results & Decisions

Reference notebook: `chunking_token_budget_validation.ipynb` (same directory).

## Executive Summary

- **Final run (Colab GPU):** `PASS=27 | FAIL=0 | SKIPPED=0 | INFO=1`.
- **Key findings:**
  1. **`tiktoken` miscounts Arabic by 2.48×** compared to BGE-M3's `XLMRobertaTokenizer` (`5,552` vs `2,240` tokens on identical Arabic text), and in the opposite direction for English (`1,319` vs `1,834`).
  2. **Character-based splitters overflow BGE-M3's `1024`-token window** in **4 out of 71** chunks, whereas BGE-M3 token-aware chunking (`600 / 100`) produced **0 violations** (max `576` tokens).
  3. **BGE-M3 silently truncates beyond `max_length=1024`**, affecting both dense and sparse outputs identically.
  4. **LangChain's `add_start_index=True` breaks with token-based overlap** (`start_index = -1` in `langchain-text-splitters 1.2.0`), so we compute absolute offsets via our own `split_with_offsets` helper.

---

## 1. Run Summary

- **Final run (Colab GPU):** `PASS=27 | FAIL=0 | SKIPPED=0 | INFO=1`.
- **First run:** `19 PASS | 1 FAIL (C3b) | 0 SKIPPED` — diagnosed and fixed in the test suite (details in Section 4).
- **Package versions:** The original notebook ran `%pip install -q FlagEmbedding langchain-text-splitters tiktoken pandas` without pinning versions; versions are locked in `backend/pyproject.toml` and `backend/uv.lock`. The `add_start_index` unit-mismatch bug was verified on `langchain-text-splitters 1.2.0`.

### Model & Tokenizer Identity (Measured at Runtime)

| Field | Value |
| --- | --- |
| `model_id` | `BAAI/bge-m3` |
| `model_revision_sha` | `5617a9f61b028005a4858fdac845db406aefb181` (recorded from `main` at run time) |
| `tokenizer_class` | `XLMRobertaTokenizer` |
| `tokenizer_vocab_size` | `250002` |
| `tokenizer.model_max_length` | `8192` |
| `padding_side` | `right` |
| `special_token_overhead` | `2` |

---

## 2. Measured Results

### C1 — Characters ≠ Tokens Across Languages

Full documents:

| Sample | Chars | BGE-M3 Tokens | BGE Chars/Token | `tiktoken` (`cl100k`) | `tiktoken / BGE` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Arabic | 8,048 | 2,240 | 3.59 | 5,552 | **2.479×** |
| English | 8,150 | 1,834 | 4.44 | 1,319 | 0.719× |
| Mixed (AR+EN) | 8,135 | 2,048 | 3.97 | 3,458 | 1.688× |
| Markdown | 10,351 | 2,888 | 3.58 | 7,142 | **2.473×** |

First 400 characters of each sample:

| Sample | Chars | BGE-M3 Tokens | `tiktoken` |
| --- | ---: | ---: | ---: |
| Arabic | 400 | 102 | 275 |
| English | 400 | 91 | 67 |
| Mixed (AR+EN) | 400 | 99 | 209 |

- **C1a PASS:** The same character length (400 chars) yields different token counts across scripts: `{'arabic': 102, 'english': 91, 'mixed': 99}`.
- **C1b PASS:** `tiktoken` diverges substantially from BGE-M3, and the bias flips direction between Arabic (`5,552` vs `2,240`) and English (`1,319` vs `1,834`).

### C2 — Token-Based vs Character-Based Splitting

| Doc | Splitter | Chunks | Min Tok | Median Tok | Max Tok | Over `1024` |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| ar | tokens 600/100 | 4 | 552 | 560 | 568 | 0 |
| ar | chars 1000/100 | 11 | 140 | 140 | 280 | 0 |
| ar | chars 2000/200 | 6 | 140 | 420 | 420 | 0 |
| ar | chars 4000/400 | 3 | 140 | 980 | **1,120** | **1** |
| ar | chars 8000/800 | 2 | 272 | 1,186 | **2,100** | **1** |
| en | tokens 600/100 | 4 | 114 | 572 | 576 | 0 |
| en | chars 1000/100 | 16 | 112 | 114 | 118 | 0 |
| en | chars 2000/200 | 6 | 114 | 344 | 344 | 0 |
| en | chars 4000/400 | 3 | 226 | 802 | 806 | 0 |
| en | chars 8000/800 | 2 | 226 | 973 | **1,720** | **1** |
| mixed | tokens 600/100 | 4 | 498 | 515 | 520 | 0 |
| mixed | chars 1000/100 | 11 | 138 | 138 | 244 | 0 |
| mixed | chars 2000/200 | 6 | 138 | 382 | 382 | 0 |
| mixed | chars 4000/400 | 3 | 138 | 902 | 1,008 | 0 |
| mixed | chars 8000/800 | 2 | 266 | 1,088 | **1,910** | **1** |

- **C2a PASS:** Every token-split chunk is `<= CHUNK_SIZE` (`max=576`, limit `600`, across 12 chunks).
- **C2b PASS:** Zero token-split chunks exceeded `DOC_MAX_LEN` (`1024`).
- **C2c PASS:** Character-based splitters exceeded `1024` tokens in **4 / 71** chunks.

### C3 — Overlap Semantics & `start_index` with a Token `length_function`

**(a) Normal paragraphs (4 sentences each, separated by `\n\n`):**
- `pairs=9 | overlap=0: 9/9 | natural boundary: 9/9 | distinct overlap values: [0]`.
- **C3a PASS:** LangChain's `add_start_index` points to valid text in this no-overlap case (`9/9` pairs).
- **C3b1 PASS:** Our offsets match LangChain exactly: `ar: [0, 2030, 4058, 6020]`, `en: [0, 2552, 5098, 7635]`, `mixed: [0, 2073, 4074, 6064]`.
- **C3b2 PASS:** Overlap is `0` at natural paragraph boundaries because a single paragraph (`140` Arabic tokens / `114` English tokens) exceeds `CHUNK_OVERLAP=100`, so the splitter merges whole units without carrying a paragraph into the next chunk.

**(b) Control: single long paragraph (1,680 tokens, no `\n\n`):**

| Field | Value |
| --- | --- |
| Chunk tokens | `[598, 600, 599, 181]` |
| Overlaps (tokens) | `[100, 100, 98]` |
| Our offsets (`split_with_offsets`) | `[0, 1797, 3598, 5373]` |
| LangChain offsets (`add_start_index=True`) | `[0, 2548, -1, 2369]` |
| LangChain validity | `[True, True, False, True]` |

- **C3c0 PASS:** Identical chunks to the splitter (`n=4`) — only offset calculation differs.
- **C3c1 PASS:** Inside a long paragraph, overlap activates (`> 0` for every pair).
- **C3c2 PASS:** Overlap stays `<= CHUNK_OVERLAP` (`max=100`).
- **C3c3 PASS:** Our offsets are exact for every chunk in the long paragraph.
- **C3c4 PASS:** Our offsets are strictly monotonically increasing.
- **C3d PASS:** `add_start_index=True` fails with token-based overlap — chunk 3 returned `start_index = -1`, and the others were misaligned.
  - Root cause in `langchain-text-splitters 1.2.0` (`TextSplitter.create_documents`):
    ```python
    offset = index + previous_chunk_len - self._chunk_overlap
    index = text.find(chunk, max(0, offset))
    ```
    It assumes `chunk_overlap` is in **characters**; passing `100` **tokens** (~300–400 chars) causes `find()` to start past the true start of the next chunk.

### C4 — Markdown Chain: `MarkdownHeaderTextSplitter` → Recursive Splitter

Header sections (`h1`/`h2`/`h3`, `strip_headers=True`):

| # | Metadata | Tokens |
| --- | --- | ---: |
| 1 | `h1` | 13 |
| 2 | `h1, h2, h3` | **1,680** |
| 3 | `h1, h2` | 840 |
| 4 | `h1, h2` | 313 |

- **C4a PASS:** Heading hierarchy preserved in metadata (`h1`/`h2`/`h3`).
- **C4b PASS:** Heading lines stripped from body text.
- **C4c PASS:** Long sections exceed `CHUNK_SIZE` (2 sections, max `1,680` tokens).
- **C4d PASS:** After the chain, all chunks are `<= CHUNK_SIZE` (`n=7`, `max=568`, `median=552`).
- **C4e PASS:** Header metadata is inherited after size splitting.
- **C4f PASS:** `start_index` after the chain is section-relative, not document-relative (`local 3/3`, `global 0/3`).

### C5 — Silent Truncation in BGE-M3 at `max_length=1024`

- Token counts: prefix **1,153** | prefix+tailA **1,168** | `max_length` **1,024**.
- `max|dense diff|`: `prefix~tailA = 0.000e+00` | `tailA~tailB = 0.000e+00`.
- `max|sparse diff|`: `prefix~tailA = 0.000e+00` | `tailA~tailB = 0.000e+00`.
- Unique sparse keys: `[157, 157, 157]`.
- **C5a PASS:** Text beyond `1024` tokens is silently truncated — dense vectors are identical despite different tails.
- **C5b PASS:** Identical truncation in sparse output (`key sets equal = True`).
- **C5c PASS:** Sparse key count (`157`) is `<= max_length`.
- **C5d (control) PASS:** Within the budget (`915 < 1024`), changing the tail changes the dense vector (`diff = 1.324e-02`) and adds `12` sparse keys.

### C6 — Headroom & Complete Chunk Representation

- **C6a PASS:** Largest chunk (`568`) + section prefix = **`576` tokens `<= 1022`** (`1024 - 2` special tokens) → **`422` tokens headroom**.
- **C6b PASS:** Final content tokens appear in sparse keys — zero truncation (`[10876, 195377]`).
- **C6c PASS:** All Arabic chunks (`4/4`) are completely represented (`max_tokens=568`, min token coverage `0.6101`).

### C7 — Tokenizer `length_function` Cost (INFO)

- ~`8,400`-token document → `15` chunks.
- Token `length_fn`: `177` tokenizer calls ≈ **`0.05s`** (~`5.9 µs/token`).
- Character splitting is faster but cannot enforce the `1024`-token ceiling (C2c).

---

## 3. Decisions & Supporting Evidence

| Decision | Evidence / Basis | Decision Type |
| --- | --- | --- |
| `length_function = len(tokenizer.encode(text, add_special_tokens=False))` | C1a, C1b, C2a/C2b, C5a–d | Measured |
| Do **not** use `tiktoken` | C1b (`5,552` vs `2,240` Arabic tokens) | Measured |
| `DOC_MAX_LEN = 1024` | Retrieval baseline contract + C5a/C5b | Measured |
| `SPECIAL_OVERHEAD = 2` (`content_budget = 1022`) | Measured `add_special_tokens=True` minus `False` + C6a | Measured |
| Pin `revision = 5617a9f61b028005a4858fdac845db406aefb181` | Exact revision from run | Reproducibility |
| Lock package versions in `pyproject.toml` / `uv.lock` | `add_start_index` behavior tied to `langchain-text-splitters 1.2.0` | Reproducibility |
| `CHUNK_SIZE = 600` | Design choice (500–800 target); feasibility verified in C2a/C6a | Design + Verified |
| `CHUNK_OVERLAP = 100` | Design choice (~17% of 600); verified in C3c1/C3c2 | Design + Verified |
| Best-effort overlap (`0 <= overlap <= 100`) | C3b2 (`0` at natural `\n\n` breaks) + C3c1 (active in long paragraphs) | Behavioral + Design |
| Replace `add_start_index=True` with `split_with_offsets` | C3d (`-1` bug in 1.2.0) + C3c0/C3c3/C3c4 | Measured + Source Inspection |
| `MarkdownHeaderTextSplitter` (h1–h3, strip) → token splitter | C4a–C4e | Measured |
| Account for any embedding prefix inside the `1022` budget | C6a (`422` headroom) + C6b/C6c | Measured |
| Tokenizer cost acceptable for async worker | C7 (`~0.05s` for 8,400 tokens) | Informational |

### Finalized Contract (JSON)

```json
{
  "model_id": "BAAI/bge-m3",
  "model_revision_sha": "5617a9f61b028005a4858fdac845db406aefb181",
  "tokenizer_class": "XLMRobertaTokenizer",
  "tokenizer_vocab_size": 250002,
  "doc_max_length": 1024,
  "special_token_overhead": 2,
  "content_token_budget": 1022,
  "chunk_size_tokens": 600,
  "chunk_overlap_tokens": 100,
  "headroom_for_chunk_plus_prefix_tokens": 422,
  "length_function": "len(tokenizer.encode(text, add_special_tokens=False))",
  "overlap_semantics": "best-effort: 0 <= overlap <= CHUNK_OVERLAP; 0 at natural paragraph breaks when paragraph > overlap, > 0 inside long paragraphs",
  "start_index_rule": "Compute start_index via split_with_offsets (never LangChain add_start_index, which assumes char overlap)",
  "rule": "Every chunk <= CHUNK_SIZE tokens; any prefix added at embed time counts inside the 1022 budget"
}
```

---

## 4. First-Run Diagnosis (C3b FAIL)

- The initial run failed C3b: `min=0, median=0, max=0, target=100` — overlap between paragraph chunks was zero.
- **Root cause:** The test assumed overlap is always ~`100`, whereas `RecursiveCharacterTextSplitter` retains overlap at unit (paragraph) boundaries. Each paragraph (`140` Arabic / `114` English tokens) exceeded `CHUNK_OVERLAP=100`, producing `0` overlap at `\n\n` breaks.
- **Critical discovery:** C3a originally passed only by coincidence (because there was no overlap). Adding a single long-paragraph control (`> 600` tokens) exposed LangChain 1.2.0's `add_start_index=True` unit-mismatch bug (`start_index = -1`).
- **Resolution:** Split C3 into C3a/C3b1/C3b2 (paragraphs), C3c0–C3c4 (long paragraph + `split_with_offsets`), and C3d (bug proof). Re-run achieved `PASS=27 | FAIL=0 | SKIPPED=0 | INFO=1`.

---

## 5. Open / Out-of-Scope Items at the Time of This Run

- Table splitting (addressed in `chunking_structure_validation_report.md`).
- Comparative sweeps over alternative `CHUNK_SIZE` / `CHUNK_OVERLAP` values or sentence-level overlap.
- OCR for scanned documents (deferred to Phase 2).
- `section_start` for absolute offsets after Markdown header splitting (addressed in `chunking_structure_validation_report.md`).
