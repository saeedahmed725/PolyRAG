# PolyRAG — Evidence-Backed Multilingual & Cross-Lingual RAG Platform

> **Ask in Arabic, retrieve from English documents (and vice versa) — with zero manual translation, transparent multi-step agent traces, verifiable page citations, and measured retrieval quality.**

PolyRAG is a production-oriented **Arabic–English cross-lingual RAG platform** built around experimental evidence rather than framework defaults. Every core architectural choice—fusion math, tokenizer budget, table chunking, VRAM management, persistence layering, and observability—is backed by reproducible benchmarks and automated tests.

---

## Executive Highlights

| Metric | Measured Result | Evidence |
| --- | --- | --- |
| **Cross-Lingual Retrieval (MLQA)** | **73.00% Hit@1 · 84.17% Hit@3 · 0.7984 MRR@10** | Outperformed Dense-only (`0.7732`), RRF Filtered (`0.6629`), WSF MinMax (`0.6472`), RRF Original (`0.5157`), and BM25 (`0.3908`) across **600 queries / 4 language pairs** |
| **Token-Budget Accuracy** | **0 / 12 violations** (max `576` tokens vs `1024` limit) | Proved `tiktoken` miscounts Arabic by **`2.48×`** vs BGE-M3 `XLMRobertaTokenizer`; char-based splitting overflowed `1024` tokens in **4 / 71** chunks |
| **Decoupled Model Serving** | **50%+ RAM reduction · ~340ms warm search** | Dedicated singleton BGE-M3 microservice eliminates duplicate model replicas across API/workers and ~17s cold-starts on reload |
| **Ingestion Consistency** | **0 duplicate vectors / DB rows** on retry | Deterministic UUIDv5 point IDs + transactional DB replacement + Qdrant `replace_document_id` |
| **Engineering & Quality** | **48+ automated backend tests** · Standalone Next.js build · Multi-stage Docker | Unit, integration, embedding service, cross-workspace isolation, WebSocket E2E, and Langfuse v3 eval runner |

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | Next.js 15 (standalone), React 19, TypeScript, Tailwind CSS v4 (Light & Dark mode, Auto RTL/LTR) |
| **Backend API** | FastAPI (async), WebSockets, Pydantic v2, Argon2 (`pwdlib`) + JWT (`PyJWT`) |
| **Agent & RAG** | LangChain v1 + **Deep Agents** (`create_deep_agent`, `CompositeBackend`, `StateBackend`, `StoreBackend`) + Provider-independent `init_chat_model` |
| **Embeddings & Reranking** | Dedicated **BGE-M3 Singleton Microservice** (`app/embeddings/server.py`, `RemoteBGEM3Embedder` via `Embedder` Protocol) — single-pass Dense 1024-d + learned Sparse + optional `BAAI/bge-reranker-v2-m3` |
| **Vector Search** | Qdrant (`AsyncQdrantClient`, named vectors, custom Raw Hybrid fusion with union true scoring) |
| **Relational & Agent Persistence** | PostgreSQL 16 (SQLAlchemy 2.0 async + Alembic) + shared `psycopg_pool` for LangGraph `AsyncPostgresSaver` & `AsyncPostgresStore` |
| **Async Queue & Rate Limiting** | Redis 7 + **ARQ** worker (queue-independent ingestion service) + fixed-window rate limiter |
| **Document Parsing** | Docling (`langchain-docling`), SSRF-safe URL ingestion (`POST /api/v1/documents/url`), deterministic Arabic/RTL quality gate, structure-aware chunking |
| **Observability & Eval** | **Langfuse v3** (request-scoped `CallbackHandler`, `run_experiment`) + MLQA & chunking validation reports |
| **Infrastructure** | Docker Compose (Dev infra + Full Multi-stage Prod stack), `uv` |

---

## System Architecture

```mermaid
flowchart LR
    subgraph OFFLINE["Offline Async Ingestion Pipeline"]
        direction LR
        U["File Upload / URL Ingest (POST /documents, /documents/url)"] --> V["Validation + SHA-256 + SSRF Guard"]
        V --> Q["Redis / ARQ Queue"]
        Q --> W["ARQ Worker (ingest_document_task)"]
        W --> P["Docling Parser (ExportType.MARKDOWN)"]
        P --> QG["Arabic / RTL Quality Gate"]
        QG --> CH["Structure-Aware Chunking (BGE-M3 600/100)"]
        CH --> QD["Qdrant (Named Vectors + UUIDv5)"]
        CH --> PG1["PostgreSQL (documents + chunks)"]
    end

    EMB["Singleton Embedding Service (embedder:8001 · BGE-M3 Dense + Sparse)"]

    subgraph ONLINE["Online Agentic RAG Pipeline"]
        direction LR
        FE["Next.js UI (Light/Dark · Auto RTL · Resizable Source Drawer)"] <-->|"Keepalive WebSocket (JSON events)"| API["FastAPI (Auth + Rate Limit)"]
        API --> DA["Deep Agent (create_deep_agent)"]
        DA <-->|"Checkpoints & /memories/"| LG["Postgres (Saver + Store)"]
        DA -->|"Scoped Tool"| SD["search_documents"]
        SD --> HR["Qdrant Raw Hybrid (Union True Scoring)"]
        HR -.->|"Optional"| RR["BGE Reranker v2-m3"]
        DA -->|"Request-scoped CallbackHandler"| LF["Langfuse v3 Tracing"]
    end

    CH -->|"POST /embed"| EMB
    SD -->|"POST /embed"| EMB
```

---

## Evidence-Backed Engineering Decisions

### 1. Raw Hybrid Fusion (`0.5·dense + 0.5·sparse`) over RRF, MinMax, and BM25

- **Decision:** Bypassed `langchain-qdrant`'s built-in `RetrievalMode.HYBRID` (which relies on RRF/DBSF) and implemented **Raw Weighted Score Fusion** directly on `AsyncQdrantClient`:
  $$S_{\text{hybrid}}(q,d) = \alpha \cdot S_{\text{dense}}(q,d) + (1 - \alpha) \cdot S_{\text{sparse}}(q,d), \quad \alpha = 0.5$$
- **Measured Evidence:** Evaluated **150 queries per scenario (600 total)** on MLQA across all 4 Arabic/English language pairs ([full report](evaluation/reports/multilingual_retrieval_report.md)):

```mermaid
xychart-beta
    title "MLQA Macro-Average MRR@10 by Retrieval Method (Higher is Better)"
    x-axis ["Raw Hybrid", "BGE-M3 Dense", "RRF Filtered", "WSF MinMax", "RRF Orig", "BGE-M3 Sparse", "BM25"]
    y-axis "MRR@10" 0.0 --> 1.0
    bar [0.7984, 0.7732, 0.6629, 0.6472, 0.5157, 0.4017, 0.3908]
```

| Method | Hit@1 (%) | Hit@3 (%) | MRR@10 |
| --- | ---: | ---: | ---: |
| **Raw Hybrid (`0.5·dense + 0.5·sparse`)** | **73.00** | **84.17** | **0.7984** |
| BGE-M3 Dense | 70.00 | 81.83 | 0.7732 |
| RRF Filtered | 54.83 | 74.33 | 0.6629 |
| WSF MinMax | 51.17 | 75.17 | 0.6472 |
| RRF Original | 42.67 | 50.67 | 0.5157 |
| BGE-M3 Sparse | 35.83 | 43.17 | 0.4017 |
| BM25 | 34.84 | 42.17 | 0.3908 |

| Query → Document | Dense MRR@10 | Raw Hybrid MRR@10 | Gain | Zero Sparse Scores (%) |
| --- | ---: | ---: | ---: | ---: |
| Arabic → Arabic | 0.7027 | **0.7474** | +0.0447 | 35.08% |
| Arabic → English | 0.7702 | **0.7746** | +0.0044 | **97.28%** |
| English → Arabic | 0.7454 | **0.7584** | +0.0130 | **94.83%** |
| English → English | 0.8747 | **0.9132** | +0.0385 | 26.31% |

- **Key Scientific Finding:** In cross-lingual scenarios (`94.83%–97.28%` zero sparse scores), MinMax scaling and RRF amplify weak/noisy lexical signals and collapse cross-lingual ranking. Raw weighted fusion preserves true magnitudes.
- **Zero-Extra-Roundtrip Union Scoring:** `search_dense` and `search_sparse` run concurrently with `with_vectors=True`. Any candidate missing from one top-K list gets its **true** cosine/sparse-dot score computed locally instead of being penalized with `0.0` ([`fusion.py`](backend/app/retrieval/fusion.py)).

---

### 2. BGE-M3 Tokenizer Budget & Structure-Aware Chunking (56/56 Claims Passed)

- **Decision:** Pinned BGE-M3's `XLMRobertaTokenizer` (`revision=5617a9f61b028005a4858fdac845db406aefb181`) with `chunk_size=600`, `chunk_overlap=100`, `doc_max_len=1024`, `special_overhead=2`.
- **Measured Evidence:** Validated in [`chunking_token_budget_validation_report.md`](evaluation/reports/chunking_token_budget_validation_report.md) (**27/27 PASS**) and [`chunking_structure_validation_report.md`](evaluation/reports/chunking_structure_validation_report.md) (**29/29 PASS**):

| Language Sample | Chars | BGE-M3 Tokens | `tiktoken` (`cl100k`) | `tiktoken / BGE-M3` |
| --- | ---: | ---: | ---: | ---: |
| Arabic | 8,048 | 2,240 | 5,552 | **2.479×** |
| English | 8,150 | 1,834 | 1,319 | 0.719× |
| Mixed (AR+EN) | 8,135 | 2,048 | 3,458 | 1.688× |
| Markdown | 10,351 | 2,888 | 7,142 | **2.473×** |

- **Result:** Token-aware chunking achieved **0 / 12** overflows (max `576` tokens, leaving `439` headroom for section prefixes), whereas character-based chunking exceeded `1024` tokens in **4 / 71** chunks.
- **Structure Preservation:** `MarkdownHeaderTextSplitter` (h1–h3) + pipe-table row splitting with repeated headers + exact `PageSpan` alignment (never guessing page numbers) + deterministic Arabic/RTL `QualityReport` separating *descriptive flags* (`mixed_language`, `tables_detected`) from *problem warnings* (`arabic_text_invalid`, `possible_rtl_extraction_issue`, `suspected_text_order_corruption`).

---

### 3. Single-Pass BGE-M3 & Decoupled Singleton Embedding Service

- **Single-Pass Decision:** Used `FlagEmbedding.BGEM3FlagModel` directly so dense (`1024-d`, cosine) and learned sparse weights (`Modifier.NONE`) are generated in **one forward pass** ([`bge_m3.py`](backend/app/embeddings/bge_m3.py)).
- **Decoupled Microservice (`server.py` + `client.py`):** Loading `BAAI/bge-m3` (~2.3 GB) separately inside both the FastAPI API server and the ARQ worker caused memory pressure (scaling as $(N_{\text{API}} + M_{\text{worker}}) \times 2.3\text{ GB}$ on top of Docling) and ~17s cold-starts on every API reload. Extracting BGE-M3 into a dedicated singleton FastAPI service ([`server.py`](backend/app/embeddings/server.py), `POST /embed`, preloaded on startup) behind the existing `Embedder` Protocol cuts RAM by **50%+** and keeps warm searches at **~340ms**.
- **Why Custom FastAPI over TEI / OpenAI `/v1/embeddings`:** Standard `/v1/embeddings` endpoints only return dense vectors, whereas PolyRAG requires BGE-M3's single-pass dense + learned sparse lexical weights for Qdrant hybrid search.
- **Zero-Friction Local Fallback:** [`build_embedder()`](backend/app/embeddings/client.py) returns `RemoteBGEM3Embedder` when `POLYRAG_EMBEDDING_SERVICE_URL` is set and falls back to local `BGEM3Embedder` when unset, keeping unit tests fast and offline.
- **Production Guards:** Process-wide model cache, serialized inference execution, async thread offloading, and an optional pluggable `BGEReranker` (`BAAI/bge-reranker-v2-m3`, disabled by default via `POLYRAG_RERANKER_ENABLED=false`) for controlled ablation studies against the Raw Hybrid baseline ([`reranker.py`](backend/app/retrieval/reranker.py)).

---

### 4. Deep Agents, Dual-Layer Persistence & Real v2 WebSocket Streaming

- **Decision:** Built conversational RAG with LangChain **Deep Agents** (`create_deep_agent`) + `CompositeBackend` (`StateBackend` for ephemeral scratch files + `StoreBackend` for `/memories/` strictly namespaced to `(user_id, workspace_id)`).
- **Security by Construction:** The `search_documents` tool (`response_format="content_and_artifact"`) binds `workspace_id` and `document_ids` via server-side closure (`RetrievalContext`) so the LLM can never override or leak across workspaces ([`chain.py`](backend/app/rag/chain.py)).
- **Dual-Layer Persistence:** Why keep both LangGraph tables *and* application tables on the same PostgreSQL instance?
  - **Runtime Layer (`AsyncPostgresSaver` + `AsyncPostgresStore`):** Shared `psycopg_pool.AsyncConnectionPool` holding opaque `msgpack` checkpoints, tool state, and cross-thread `/memories/`.
  - **Product / Read-Model Layer (`messages` + `message_sources`):** Stores clean conversation history, **`steps` (JSON)** for instant collapsible agent trace reload in the UI without decoding `msgpack`, and FK-linked citations. Deleting a conversation deletes both the SQL row and calls `checkpointer.adelete_thread(conversation_id)`.

```mermaid
sequenceDiagram
    actor User
    participant FE as Next.js Client
    participant API as FastAPI WebSocket
    participant DA as Deep Agent (LangGraph)
    participant QD as Qdrant (Raw Hybrid)
    participant PG as PostgreSQL
    participant LF as Langfuse v3

    User->>FE: Send question (AR/EN)
    FE->>API: WS {"type":"message","question","document_ids"}
    API->>PG: Save user Message + check Redis rate limit
    API->>DA: stream_agent_events (v2: messages + updates)
    DA-->>LF: Request-scoped CallbackHandler trace
    DA->>API: AIMessage.tool_calls -> tool_start
    API-->>FE: {"event":"tool_start", ...}
    DA->>QD: search_documents (workspace filter enforced)
    QD-->>DA: Fused chunks + Citation artifacts
    DA->>API: ToolMessage.artifact -> sources + tool_end (duration_ms)
    API-->>FE: {"event":"sources", ...} & {"event":"tool_end", ...}
    DA-->>API: AIMessageChunk.content_blocks (reasoning + text)
    API-->>FE: {"event":"thinking" / "token", ...}
    API->>PG: Save assistant Message (content, steps) + MessageSource
    API-->>FE: {"event":"done","data":{"message_id","steps","sources"}}
```

```mermaid
erDiagram
    USERS ||--o{ WORKSPACES : owns
    WORKSPACES ||--o{ DOCUMENTS : contains
    WORKSPACES ||--o{ CONVERSATIONS : contains
    DOCUMENTS ||--o{ CHUNKS : indexed_as
    CONVERSATIONS ||--o{ MESSAGES : has
    MESSAGES ||--o{ MESSAGE_SOURCES : cites
    CHUNKS ||--o{ MESSAGE_SOURCES : referenced_by

    USERS {
        uuid id PK
        string email UK
        string password_hash
    }
    DOCUMENTS {
        uuid id PK
        uuid workspace_id FK
        string status
        string processing_stage
        int chunk_count
        string content_hash
    }
    CHUNKS {
        uuid id PK
        uuid document_id FK
        int chunk_index
        string vector_id
        int page_start
        int page_end
    }
    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        string role
        text content
        json steps
    }
    MESSAGE_SOURCES {
        uuid id PK
        uuid message_id FK
        uuid chunk_id FK
        float retrieval_score
    }
```

- **Real-Time UX Reliability:** Proactive keepalive WebSocket (`ping`/`pong` heartbeat every `25s`, auto-reconnect on unexpected drop, clean streaming stop state), real LangGraph cancellation with partial state sync, non-blocking parallel title generation after the first turn completes, and a resizable `SourceDrawer` (metadata inspection, chunk download, expand/restore, and Library jump).

---

### 5. Idempotent Async Worker (ARQ) & Security Guarantees

- **Queue-Independent Service:** [`ingestion_service.py`](backend/app/services/ingestion_service.py) orchestrates parsing → quality gate → chunking → embedding → Qdrant/DB upsert independently of ARQ.
- **Safe Retries & Memory Hygiene:** Non-transient failures (`NeedsOCR`, `IngestionError`) record status cleanly without wasting retries; transient errors re-raise for ARQ backoff, and transient Docling parse buffers are released before embedding.
- **End-to-End URL Ingestion & Security Hardening:** Both file uploads (`POST /api/v1/documents`) and SSRF-safe URL ingestion (`POST /api/v1/documents/url`, with DNS IP pinning in [`guards.py`](backend/app/ingestion/parsers/guards.py)) are wired through the API, ARQ worker, Library view, and Chat composer. Protected by Argon2 password hashing (`pwdlib`), JWT access/refresh tokens, mandatory ownership checks (`404` / WS `4403`), Redis fixed-window rate limiting, and UUID storage filenames.

---

### 6. Observability & Experiment Tracking (Langfuse v3)

- **Production Tracing:** [`observability.py`](backend/app/rag/observability.py) initializes Langfuse once via `init_langfuse(settings)` and attaches a fresh request-scoped `CallbackHandler` with `langfuse_session_id`, `langfuse_user_id`, `workspace_id`, `alpha`, and `reranker_enabled`.
- **Automated RAG Evaluation:** [`evaluation/rag/run_langfuse_eval.py`](evaluation/rag/run_langfuse_eval.py) runs side-by-side experiments against [`rag_golden_sample.json`](evaluation/datasets/rag_golden_sample.json) with 4 metrics ([`evaluators.py`](backend/app/rag/evaluators.py)):
  1. `citation_validity` (code check: cited filenames & page ranges must exist in retrieved sources)
  2. `language_match` (code check: Arabic/English answer matches question script)
  3. `abstention` (code check: proper Arabic/English abstention on unanswerable queries)
  4. `faithfulness` & `answer_relevance` (LLM-as-a-Judge JSON scorer)

---

## Repository Structure

```text
polyrag/
├── backend/
│   ├── app/
│   │   ├── api/                 # dependencies.py (auth, ownership, rate limit) + routes/
│   │   │   └── routes/          # auth.py, workspaces.py, documents.py, chat.py (REST + WS)
│   │   ├── core/                # config.py, helpers.py, security.py (Argon2 + JWT)
│   │   ├── database/            # postgres.py, qdrant.py, langgraph.py (Saver + Store)
│   │   ├── embeddings/          # bge_m3.py, server.py (singleton API), client.py (remote/local factory)
│   │   ├── ingestion/           # parsers/, cleaning/, quality/, chunking/, pipeline.py
│   │   ├── models/              # SQLAlchemy 2.0 async ORM entities
│   │   ├── rag/                 # prompts.py, context_builder.py, chain.py, streaming.py,
│   │   │                        # observability.py, evaluators.py
│   │   ├── retrieval/           # dense.py, sparse.py, fusion.py, reranker.py, retriever.py
│   │   ├── schemas/             # Pydantic request/response contracts
│   │   ├── services/            # ingestion_service.py (queue-independent)
│   │   ├── workers/             # settings.py, tasks/ingest_document.py (ARQ)
│   │   └── main.py              # FastAPI app factory & lifespan
│   ├── migrations/              # Alembic async migrations
│   ├── tests/                   # api/, rag/, embeddings/, database/, workers/, retrieval/, ingestion/
│   ├── Dockerfile               # Multi-stage uv build (non-root runtime)
│   ├── pyproject.toml
│   └── uv.lock
├── frontend/
│   ├── app/                     # Next.js 15 App Router (layout.tsx, page.tsx, globals.css)
│   ├── components/              # auth/, layout/, chat/, sources/, upload/, settings/
│   ├── lib/                     # api.ts, ws.ts, theme.tsx, types.ts
│   └── Dockerfile               # Multi-stage standalone build (non-root runner)
├── evaluation/
│   ├── datasets/                # rag_golden_sample.json
│   ├── ingestion/               # Token budget & structure validation notebooks
│   ├── rag/                     # run_langfuse_eval.py
│   ├── retrieval/               # MLQA hybrid retrieval eval notebook
│   └── reports/                 # Measured evaluation reports
├── docker-compose.yml           # Local dev infrastructure (Postgres, Redis, Qdrant)
├── docker-compose.prod.yml      # Full production stack (migrate, api, worker, frontend, infra)
└── .env.example
```

---

## Quickstart

### Option A — Local Development (Recommended for Active Coding)

```powershell
# 1. Configure environment
Copy-Item .env.example .env

# 2. Start infrastructure (PostgreSQL, Redis, Qdrant)
docker compose up -d

# 3. Apply database migrations
cd backend
uv run alembic upgrade head

# 4. Terminal 1 — Start Singleton BGE-M3 Embedding Service (set POLYRAG_EMBEDDING_SERVICE_URL=http://localhost:8001 in .env)
uv run uvicorn app.embeddings.server:app --host 0.0.0.0 --port 8001

# 5. Terminal 2 — Start ARQ ingestion worker
uv run arq app.workers.settings.WorkerSettings

# 6. Terminal 3 — Start FastAPI server (http://localhost:8000/docs)
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 7. Terminal 4 — Start Next.js frontend (http://localhost:3000)
cd ..\frontend
npm install
npm run dev
```

#### Using Any OpenAI-Compatible LLM Provider

`build_chat_model()` uses LangChain's `init_chat_model`, so switching providers is a `.env` change:

```env
POLYRAG_LLM_MODEL=openai:glm-5.3-flash
POLYRAG_LLM_BASE_URL=https://backend.sovereigneg.com/v1
POLYRAG_LLM_API_KEY=<your-api-key>
POLYRAG_LLM_TEMPERATURE=0.0
```

### Option B — Full Production Stack (Docker Compose)

```powershell
docker compose -f docker-compose.prod.yml up -d --build
```

Runs `postgres`, `redis`, `qdrant`, one-shot `migrate` (`alembic upgrade head`), `embedder` (singleton BGE-M3 service on port `8001` with healthcheck), `api` (`uvicorn`), `worker` (`arq`), and `frontend` (Next.js standalone) with shared `polyrag_uploads` and `polyrag_hf_cache` volumes and non-root containers.

---

## Testing & Evaluation

```powershell
# Backend lint + tests (unit, integration, isolation, WebSocket E2E)
cd backend
uv run ruff check app migrations tests
uv run pytest tests/api tests/rag tests/database tests/workers tests/retrieval tests/ingestion/test_config.py -v

# Frontend production build check
cd ..\frontend
npm run build

# Offline Langfuse evaluation experiment
cd ..\backend
uv run python ../evaluation/rag/run_langfuse_eval.py `
    --name raw-hybrid-baseline `
    --workspace-id <WORKSPACE_UUID> `
    --dataset ../evaluation/datasets/rag_golden_sample.json
```

---

## License

All rights reserved.

This project is publicly visible for portfolio and
evaluation purposes only. Reuse requires written permission.