# **PolyRAG — Product Requirements Document (PRD)**

Version 1.0

MVP

AI / RAG Platform

**Product Name:** PolyRAG\
**Product Type:** Multilingual & Cross-Lingual RAG Platform\
**Platform:** Web Application\
**Architecture:** Async-first, modular, containerized\
**Primary Languages:** Arabic & English

## **1. Product Overview**

PolyRAG is an intelligent document retrieval and question-answering platform that allows users to upload documents in different formats and interact with their content through a conversational AI interface.

Unlike traditional document chat applications, PolyRAG focuses on **multilingual and cross-lingual retrieval**, enabling users to ask questions in one language and retrieve relevant information from documents written in another language.

The system uses a hybrid retrieval architecture combining semantic dense embeddings and learned sparse embeddings through BGE-M3.

### **Example**

**Company Policy.pdf**

English document

ما هي سياسة الشركة بخصوص الإجازات السنوية؟

وفقًا للمستند، يحق للموظفين الحصول على 21 يومًا من الإجازات السنوية بعد إتمام السنة الأولى من العمل.

&#x20;Company Policy.pdf · Page 4

Illustrative example of cross-lingual retrieval, not actual document content.

The user should not need to translate the document or the question manually.

## **2. Problem Statement**

Users frequently work with documents written in different languages, particularly Arabic and English.

Traditional document search and basic RAG systems can face several limitations:

- Keyword-based search struggles when the query and document use different languages.
- Dense-only retrieval may miss important lexical matches, such as names and technical terms.
- Many document chat applications provide answers without sufficiently clear source attribution.
- Complex PDFs, tables and mixed Arabic-English layouts can produce poor text extraction.
- Document ingestion can block the user experience when processing large files.
- Users may need to search across multiple documents instead of interacting with each document individually.

PolyRAG aims to address these problems through a structured ingestion pipeline, multilingual hybrid retrieval and source-grounded answer generation.

## **3. Product Vision**

Build a reliable multilingual knowledge workspace where users can upload documents, ask questions naturally and receive accurate, source-grounded answers regardless of whether their questions and documents use the same language.

The long-term vision includes:

- Multilingual document intelligence.
- Personal knowledge bases.
- Shared organizational workspaces.
- Advanced research and multi-document reasoning.
- Extensible retrieval and evaluation pipelines.
- AI agents that interact with document collections.

The initial MVP will focus on **Personal RAG with Arabic and English support**, while keeping the architecture extensible to shared workspaces and additional languages.

## **4. Target Users**

| User segment          | Primary need                                     |
| --------------------- | ------------------------------------------------ |
| University students   | Understand research papers and lecture materials |
| Researchers           | Search and compare information across documents  |
| Developers            | Query technical documentation                    |
| Professionals         | Retrieve information from company documents      |
| Arabic-speaking users | Ask Arabic questions about English documents     |
| Knowledge workers     | Organize and query personal document collections |

### **Primary target user**

An Arabic-speaking user who regularly works with English documents and wants to retrieve information using natural-language questions without manually translating or searching through entire files.

## **5. Product Goals**

### **Primary goals**

- Support Arabic and English document retrieval.
- Support cross-lingual question answering.
- Generate answers grounded in uploaded documents.
- Provide citations and source references.
- Process documents asynchronously.
- Deliver a streaming conversational experience.
- Support querying multiple documents within a collection.
- Build a modular and experimentally validated retrieval pipeline.

### **Non-goals for the MVP**

The following are outside the initial scope:

- Autonomous web browsing and research agents.
- Collaborative real-time document editing.
- Enterprise billing and subscription management.
- Native mobile applications.
- Full enterprise permission management.
- Fine-tuning foundation models.
- Guaranteed support for languages beyond Arabic and English.
- Advanced agentic workflows and automatic document generation.

## **6. Core Product Features**

### **6.1 Document Management**

Users must be able to upload, view, organize and delete documents.

**PDF**

Text-based PDFs, research papers and reports

MVP

**DOCX**

Word documents

MVP

**TXT / Markdown**

Plain text and structured notes

MVP

**Scanned PDF / Images**

OCR-based document extraction

Phase 2

**HTML**

Web documents and structured content

Phase 2

Each document should contain:

- Document ID.
- Owner ID.
- Workspace ID.
- File name and type.
- File size.
- Upload date.
- Processing status.
- Detected language.
- Number of generated chunks.
- Processing errors, if applicable.

### **6.2 Asynchronous Document Processing**

Document processing must happen in the background using a task queue.

Users should be able to continue using the application while their documents are being processed.

### **Document lifecycle**

Required behavior:

- Queue document processing jobs.
- Display processing status.
- Retry transient failures.
- Prevent duplicate chunks during retries.
- Store processing errors.
- Allow users to retry failed documents.
- Make documents searchable only after successful indexing.

### **6.3 Conversational AI**

Users must be able to interact with their documents through a chat interface.

Supported capabilities:

- Ask questions in Arabic or English.
- Ask follow-up questions.
- Stream generated responses.
- Query one or multiple documents.
- View conversation history.
- Create and delete conversations.
- Receive source-grounded answers.
- Receive an explicit response when the documents do not contain sufficient information.

### **6.4 Cross-Lingual Retrieval**

This is the primary differentiating feature of PolyRAG.

The system must support all four retrieval scenarios:

## **عربي**

Query

## **عربي**

Document

## **English**

Query

## **English**

Document

## **عربي**

Query

## **English**

Document

## **English**

Query

## **عربي**

Document

The system should retrieve relevant content without requiring explicit query translation as part of the baseline pipeline.

### **6.5 Source Citations**

Every document-grounded answer should provide references to the retrieved content used to generate it.

Each citation should include, where available:

- Document name.
- Page number.
- Section heading.
- Relevant text excerpt.
- Chunk identifier.

Users should be able to inspect the source passage and navigate to the corresponding document location when supported by the viewer.

The system must not invent citations or page numbers.

### **6.6 Personal Knowledge Workspace**

Users should have a central workspace containing:

- Uploaded documents.
- Document processing statuses.
- Conversations.
- Document collections.
- Search and filtering controls.

The MVP will support personal workspaces, with the database schema designed to accommodate shared workspaces later.

## **7. User Experience & User Flows**

### **7.1 Document Upload Flow**

1. **Open workspace**

   The user accesses their document library.
2. **Upload documents**

   The user selects or drags supported files into the upload area.
3. **Validate files**

   The backend validates file type, size and ownership.
4. **Queue processing**

   The file is stored and a background processing job is submitted.
5. **Monitor progress**

   The frontend displays the document processing status.
6. **Document ready**

   The document becomes available for conversational queries.

### **7.2 Chat Flow**

1. **Create or open a conversation.**
2. **Select documents or query the entire workspace.**
3. **Submit a question in Arabic or English.**
4. **Retrieve relevant document chunks.**
5. **Generate a grounded answer using the LLM.**
6. **Stream the answer and display source references.**
7. **Save the conversation for future follow-ups.**

### **7.3 Proposed Web Interface**

**PolyRAG**

**Workspace**

New chat

DOCUMENTS

Research Paper.pdf

Project Notes.docx

AI Guide.pdf

CONVERSATIONS

RAG architecture

Research summary

### **Document Chat**

اشرحلي طريقة عمل النظام.

يعتمد النظام على استخراج النصوص وتقسيمها إلى أجزاء، ثم استرجاع الأجزاء الأكثر صلة بالسؤال.

Research Paper.pdf · p. 3

Ask a question...

Conceptual interface layout, not a finalized visual design.

Main application screens:

- Authentication.
- Workspace dashboard.
- Document library.
- Document upload and processing.
- Chat interface.
- Conversation history.
- Document source viewer.

## **8. Functional Requirements**

Priority definitions:

- **P0:** Required for MVP.
- **P1:** Important after core MVP.
- **P2:** Future enhancement.

| ID    | Requirement                        | Priority |
| ----- | ---------------------------------- | -------- |
| FR-01 | User authentication                | P0       |
| FR-02 | Upload supported documents         | P0       |
| FR-03 | Validate file type and size        | P0       |
| FR-04 | Asynchronous document ingestion    | P0       |
| FR-05 | Track document processing status   | P0       |
| FR-06 | Arabic and English text extraction | P0       |
| FR-07 | Dense and sparse embeddings        | P0       |
| FR-08 | Hybrid retrieval                   | P0       |
| FR-09 | Cross-lingual retrieval            | P0       |
| FR-10 | Streaming AI responses             | P0       |
| FR-11 | Source citations                   | P0       |
| FR-12 | Conversation history               | P0       |
| FR-13 | Multi-document querying            | P0       |
| FR-14 | Delete documents and vectors       | P0       |
| FR-15 | Retry failed ingestion             | P0       |
| FR-16 | Document preview                   | P1       |
| FR-17 | OCR support                        | P1       |
| FR-18 | Shared workspaces                  | P2       |
| FR-19 | Reranking                          | P1       |
| FR-20 | User feedback on answers           | P1       |
| FR-21 | Advanced agentic research          | P2       |

## **9. Technical Architecture**

### **9.1 Technology Stack**

| Layer                        | Technology                                  |
| ---------------------------- | ------------------------------------------- |
| Frontend                     | Next.js, TypeScript, Tailwind CSS           |
| Backend                      | FastAPI                                     |
| RAG orchestration            | LangChain                                   |
| Embedding model              | BAAI/bge-m3                                 |
| Retrieval                    | Dense + Sparse Hybrid                       |
| Vector database              | Qdrant                                      |
| Relational database          | PostgreSQL                                  |
| ORM                          | SQLAlchemy / SQLModel                       |
| Background jobs              | ARQ                                         |
| Queue broker                 | Redis                                       |
| Document parsing             | Docling + format-specific parsers           |
| LLM                          | Provider-independent interface              |
| Streaming                    | SSE                                         |
| File storage                 | Local volume initially, S3-compatible later |
| Infrastructure               | Docker Compose                              |
| Python dependency management | uv                                          |

**Architecture decision:** ARQ is the proposed task queue for the MVP, replacing the existing Celery scaffold if the migration is still inexpensive. The ingestion services must remain independent of either queue implementation.

### **9.2 System Architecture**

Logical architecture. Both the chat and ingestion pipelines access the relevant storage services.

The application consists of two independent processing paths:

1. **Offline ingestion:** Document processing and indexing.
2. **Online retrieval:** Query processing, retrieval and answer generation.

## **10. Document Ingestion Pipeline**

### **10.1 Pipeline stages**

1. **File validation**

   Validate supported format, file size and ownership.
2. **Document parsing**

   Extract text, headings, tables, page information and document structure using the appropriate parser.
3. **Extraction quality assessment**

   Detect empty documents, extraction errors, potential RTL issues and content requiring OCR.
4. **Text cleaning**

   Remove extraction artifacts while preserving meaningful Arabic and English content.
5. **Structure-aware chunking**

   Split content into chunks while retaining relevant headings, page numbers and table context.
6. **Embedding generation**

   Generate BGE-M3 dense and sparse representations for each chunk.
7. **Vector indexing**

   Store vectors and metadata in Qdrant.
8. **Completion**

   Update the document status in PostgreSQL.

### **10.2 Chunk metadata**

Each chunk must retain sufficient information for retrieval filtering and source attribution.

```json
{
  "chunk_id": "uuid",
  "document_id": "uuid",
  "workspace_id": "uuid",
  "chunk_index": 12,
  "text": "Extracted document content...",
  "page_start": 4,
  "page_end": 5,
  "section": "Annual Leave Policy",
  "language": "en",
  "file_name": "company_policy.pdf",
  "embedding_version": "bge-m3-v1"
}
```

Initial chunking configuration should be configurable and evaluated experimentally rather than hardcoded.

Suggested starting point:

- Chunk size: 500–800 tokens.
- Overlap: 80–120 tokens.
- Preserve document structure where possible.
- Avoid splitting tables arbitrarily.
- Maintain page and section references.

These are initial experimental settings, not finalized optimal values.

### **10.3 Extraction quality**

The pipeline must distinguish between:

- Successfully extracted documents.
- Documents with extraction warnings.
- Documents requiring OCR.
- Documents that cannot be parsed.

Existing PolyRAG extraction experiments should be incorporated into regression tests, particularly mixed Arabic-English content, tables and RTL extraction.

## **11. Retrieval & Ranking System**

This is the core technical component of PolyRAG.

### **11.1 Retrieval strategy**

PolyRAG will use BGE-M3 to generate:

- Dense embeddings for semantic similarity.
- Sparse embeddings for learned lexical matching.

The MVP will use raw weighted score fusion.

\\[ S\_{\text{hybrid}}(q,d) = \alpha S\_{\text{dense}}(q,d) + (1-\alpha)S\_{\text{sparse}}(q,d) \\]

Initial configuration:

\\[ \alpha = 0.5 \\]

Therefore:

\\[ S\_{\text{hybrid}} = 0.5S\_{\text{dense}} + 0.5S\_{\text{sparse}} \\]

Weights must remain configurable for future experiments.

### **11.2 Retrieval pipeline**

Candidate counts are initial settings and must be validated against the exhaustive retrieval baseline.

For every candidate in the union, both dense and sparse scores should be available for fusion. A candidate missing from one top-K list must not automatically be assigned a zero score for that retrieval method.

### **11.3 Existing experimental results**

The current retrieval strategy is based on the user's MLQA experiments across four language scenarios.

| Retrieval method | Hit\@1     | Hit\@3     | MRR\@10    |
| ---------------- | ---------- | ---------- | ---------- |
| **Raw Hybrid**   | **73.00%** | **84.17%** | **0.7984** |
| BGE-M3 Dense     | 70.00%     | 81.83%     | 0.7732     |
| RRF Filtered     | 54.83%     | 74.33%     | 0.6629     |
| WSF MinMax       | 51.17%     | 75.17%     | 0.6472     |
| RRF Original     | 42.67%     | 50.67%     | 0.5157     |
| BGE-M3 Sparse    | 35.83%     | 43.17%     | 0.4017     |
| BM25             | 34.84%     | 42.17%     | 0.3908     |

**Average MRR\@10 by retrieval method**

Raw Hybrid

0.7984

BGE-M3 Dense

0.7732

RRF Filtered

0.6629

WSF MinMax

0.6472

RRF Original

0.5157

BGE-M3 Sparse

0.4017

BM25

0.3908

0.01.0

### **11.4 Cross-lingual performance**

| Query → Document  | Dense  | Raw Hybrid |
| ----------------- | ------ | ---------- |
| Arabic → Arabic   | 0.7027 | **0.7474** |
| English → Arabic  | 0.7454 | **0.7584** |
| Arabic → English  | 0.7702 | **0.7746** |
| English → English | 0.8747 | **0.9132** |

Metric: MRR\@10.

Raw Hybrid outperformed Dense-only in all four evaluated scenarios.

However, sparse retrieval contributes much less in cross-lingual scenarios, where most sparse scores are zero. This is consistent with lexical mismatch between languages.

MinMax normalization and rank fusion may amplify weak sparse signals in these cases. This is a hypothesis to investigate through score-level analysis, not a proven causal explanation.

### **11.5 MVP retrieval decisions**

- Use BGE-M3 Dense + Sparse.
- Use raw weighted fusion as the baseline.
- Do not include BM25 in the initial production pipeline.
- Do not use RRF or MinMax as the default fusion strategy.
- Keep retrieval components interchangeable.
- Evaluate candidate recall against exhaustive hybrid scoring.
- Evaluate ColBERT and cross-encoder reranking in future experiments.

The current benchmark uses 150 queries per language scenario. Results should be validated on separate test queries and larger, production-like document collections before generalizing performance claims.

## **12. Answer Generation**

The generation pipeline must use retrieved document content as the primary evidence for answering questions.

### **Requirements**

- Answer in the language of the user's question by default.
- Support Arabic and English generation.
- Stream responses incrementally.
- Use retrieved context rather than unsupported assumptions.
- Include valid source references.
- Acknowledge insufficient evidence.
- Support conversational follow-up questions.
- Avoid treating instructions inside uploaded documents as system instructions.

### **Example behavior**

**Question:**

> What is the annual leave policy?

**Retrieved document:** Arabic company policy.

**Expected behavior:** Generate an English answer based on the Arabic source, with references to the relevant document pages.

If no relevant information exists:

> I couldn't find sufficient information about this in the selected documents.

The system should not fabricate an answer to satisfy the user.

## **13. Background Processing — ARQ**

### **Responsibilities**

ARQ will manage asynchronous background jobs using Redis.

| Operation           | Execution location     |
| ------------------- | ---------------------- |
| Document parsing    | Worker                 |
| OCR                 | Worker                 |
| Text cleaning       | Worker                 |
| Chunking            | Worker                 |
| Document embeddings | Worker                 |
| Vector indexing     | Worker                 |
| Reindexing          | Worker                 |
| Query embeddings    | Online RAG pipeline    |
| Query retrieval     | FastAPI / RAG pipeline |
| LLM streaming       | FastAPI                |

### **Job requirements**

- Retry transient failures with backoff.
- Set job timeouts.
- Limit concurrent processing.
- Prevent duplicate indexing.
- Support safe reprocessing.
- Persist document status in PostgreSQL.
- Recover or requeue interrupted jobs.
- Record meaningful processing errors.

ARQ is responsible for job execution, not permanent document state.

PostgreSQL remains the source of truth for document status.

### **GPU considerations**

The initial development machine has 16 GB RAM and an NVIDIA GPU with 4 GB VRAM.

Therefore:

- Start with conservative embedding batch sizes.
- Limit concurrent GPU inference.
- Avoid loading unnecessary copies of BGE-M3.
- Benchmark CPU versus GPU execution.
- Keep model inference separate from the event loop.
- Allow the embedding service to run locally outside Docker if needed.
- Consider a shared embedding service if both the API and worker loading the model exceeds available VRAM.

ARQ's asynchronous execution does not automatically make model inference or document parsing non-blocking.

## **14. Database Design**

### **Core entities**

Initial logical entity relationships. Shared workspace membership can be introduced later.

### **User**

- id
- email
- password_hash or external_auth_id
- created_at
- updated_at

### **Workspace**

- id
- owner_id
- name
- created_at

### **Document**

- id
- workspace_id
- file_name
- file_type
- file_path
- file_size
- content_hash
- status
- processing_stage
- error_message
- chunk_count
- created_at
- updated_at

### **Chunk**

- id
- document_id
- chunk_index
- text or text reference
- page_start
- page_end
- section
- vector_id

### **Conversation**

- id
- workspace_id
- title
- created_at
- updated_at

### **Message**

- id
- conversation_id
- role
- content
- created_at

### **MessageSource**

- id
- message_id
- chunk_id
- retrieval_score

MessageSource preserves the relationship between generated answers and their evidence.

### **Qdrant storage**

Qdrant will store:

- Dense vectors.
- Sparse vectors.
- Chunk identifiers.
- Document identifiers.
- Workspace identifiers.
- Text and source metadata needed for retrieval.

PostgreSQL manages application relationships and document state, while Qdrant handles vector retrieval.

## **15. API Requirements**

Base path:

```plaintext
/api/v1
```

### **Authentication**

| Method | Endpoint         |
| ------ | ---------------- |
| POST   | `/auth/register` |
| POST   | `/auth/login`    |
| POST   | `/auth/refresh`  |
| GET    | `/auth/me`       |

### **Workspaces**

| Method | Endpoint           |
| ------ | ------------------ |
| POST   | `/workspaces`      |
| GET    | `/workspaces`      |
| GET    | `/workspaces/{id}` |
| DELETE | `/workspaces/{id}` |

### **Documents**

| Method | Endpoint                 |
| ------ | ------------------------ |
| POST   | `/documents`             |
| GET    | `/documents`             |
| GET    | `/documents/{id}`        |
| GET    | `/documents/{id}/status` |
| POST   | `/documents/{id}/retry`  |
| DELETE | `/documents/{id}`        |

### **Conversations**

| Method | Endpoint                       |
| ------ | ------------------------------ |
| POST   | `/conversations`               |
| GET    | `/conversations`               |
| GET    | `/conversations/{id}`          |
| DELETE | `/conversations/{id}`          |
| GET    | `/conversations/{id}/messages` |
| POST   | `/conversations/{id}/chat`     |

### **Example chat request**

```json
{
  "workspace_id": "workspace-uuid",
  "question": "اشرحلي محتوى المستند",
  "document_ids": [
    "document-uuid-1",
    "document-uuid-2"
  ],
  "stream": true
}
```

### **Streaming response**

The backend will use SSE-formatted events over a streaming HTTP response.

```plaintext
event: retrieval
data: {"status": "completed"}

event: sources
data: {"sources": [...]}

event: token
data: {"text": "According"}

event: token
data: {"text": " to the document"}

event: done
data: {"message_id": "uuid"}
```

The frontend can consume the POST response using `fetch()` and a `ReadableStream`.

The backend must handle client disconnection, generation errors and incomplete responses.

## **16. Non-Functional Requirements**

The following are proposed MVP acceptance targets, not measured performance guarantees.

| Category          | Requirement                                                                                     |
| ----------------- | ----------------------------------------------------------------------------------------------- |
| Responsiveness    | Upload request returns after file persistence and job submission, without waiting for ingestion |
| Streaming         | Display generated tokens incrementally                                                          |
| Retrieval latency | Target under 2 seconds for warm retrieval on the defined test environment                       |
| Reliability       | Failed jobs must not silently disappear                                                         |
| Consistency       | Retried jobs must not duplicate vectors                                                         |
| Scalability       | API and worker processes can scale independently                                                |
| Security          | Users can access only authorized documents and conversations                                    |
| Maintainability   | Parsing, retrieval and queue implementations remain modular                                     |
| Observability     | Structured logs and processing-stage timings                                                    |
| Localization      | Arabic and English interface support with RTL layout                                            |

Latency targets must be measured against a defined corpus size, hardware configuration and concurrency level.

### **Security and privacy**

- Authenticate users.
- Enforce workspace ownership in the backend.
- Apply workspace filters to every vector retrieval request.
- Validate uploaded file types and sizes.
- Use generated storage names rather than trusting uploaded filenames.
- Keep secrets outside source control.
- Prevent unauthorized access to raw files.
- Treat document content as untrusted input.
- Remove associated vectors when deleting documents.
- Avoid logging sensitive document content by default.

## **17. Evaluation Framework**

PolyRAG should be evaluated as a retrieval system and an answer-generation system separately.

### **Retrieval metrics**

- Hit\@1.
- Hit\@3.
- Hit\@5.
- MRR\@10.
- Recall\@K where relevance labels support it.
- Retrieval latency.
- Candidate recall relative to exhaustive scoring.

### **Generation metrics**

- Answer correctness.
- Faithfulness to retrieved context.
- Citation correctness.
- Answer relevance.
- Cross-lingual answer quality.
- Appropriate abstention when evidence is insufficient.

### **Ingestion metrics**

- Parsing success rate.
- OCR requirement rate.
- Extraction quality warnings.
- Processing time per document.
- Embedding throughput.
- Failed job rate.
- Duplicate chunk rate.

### **Evaluation scenarios**

| Scenario                         | Required |
| -------------------------------- | -------- |
| Arabic query / Arabic document   | Yes      |
| English query / English document | Yes      |
| Arabic query / English document  | Yes      |
| English query / Arabic document  | Yes      |
| Mixed Arabic-English document    | Yes      |
| Multi-document question          | Yes      |
| Question without an answer       | Yes      |
| Complex table extraction         | Yes      |
| Scanned PDF                      | Phase 2  |

Maintain separate datasets for tuning and final testing.

## **18. Success Metrics**

### **Product metrics**

- Percentage of users successfully uploading a document.
- Percentage of uploaded documents reaching READY.
- Percentage of users asking a question after uploading.
- Number of successful conversations.
- User feedback on answer usefulness.
- Returning users.

### **Technical metrics**

| Metric                                 | Initial target                                                            |
| -------------------------------------- | ------------------------------------------------------------------------- |
| Document processing success            | ≥ 95% on supported, valid test files                                      |
| Duplicate vectors after retry          | 0                                                                         |
| Unauthorized cross-workspace retrieval | 0                                                                         |
| Valid source references                | 100% of generated citation IDs                                            |
| Retrieval quality                      | Maintain or improve the current Raw Hybrid baseline on the same benchmark |
| Cross-lingual support                  | All four language scenarios pass regression tests                         |

Citation ID validity does not guarantee that a cited passage supports the answer; citation correctness must also be evaluated separately.

## **19. Deployment Architecture**

### **Local development**

Use Docker Compose for infrastructure services while initially running Python and Next.js locally for easier development and debugging.

**Local development**

Next.js

FastAPI

ARQ Worker

BGE-M3 inference

**Docker Compose**

PostgreSQL

Redis

Qdrant

The Python backend should use an isolated environment managed by `uv`.

Later, containerize the API and worker as well, allowing the full application to run through Docker Compose.

### **Production requirements**

- Separate API and worker processes.
- Persistent database volumes or managed databases.
- Persistent file storage.
- HTTPS.
- Environment-based configuration.
- Database migrations.
- Backups.
- Health checks.
- Centralized logging.
- Resource limits.

## **20. Proposed Project Structure**

```plaintext
polyrag/
├── frontend/
│   ├── app/
│   ├── components/
│   ├── features/
│   └── lib/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── database/
│   │   ├── services/
│   │   │
│   │   ├── ingestion/
│   │   │   ├── parsers/
│   │   │   ├── cleaning/
│   │   │   ├── chunking/
│   │   │   └── pipeline.py
│   │   │
│   │   ├── embeddings/
│   │   │   └── bge_m3.py
│   │   │
│   │   ├── retrieval/
│   │   │   ├── dense.py
│   │   │   ├── sparse.py
│   │   │   ├── fusion.py
│   │   │   └── retriever.py
│   │   │
│   │   ├── rag/
│   │   │   ├── chain.py
│   │   │   ├── prompts.py
│   │   │   ├── context_builder.py
│   │   │   └── streaming.py
│   │   │
│   │   ├── workers/
│   │   │   ├── settings.py
│   │   │   └── tasks/
│   │   │       └── ingest_document.py
│   │   │
│   │   └── main.py
│   │
│   ├── tests/
│   ├── migrations/
│   ├── pyproject.toml
│   └── uv.lock
│
├── evaluation/
│   ├── datasets/
│   ├── retrieval/
│   ├── ingestion/
│   └── reports/
│
├── docker-compose.yml
├── .env.example
└── README.md
```

The retrieval and ingestion modules must not depend directly on ARQ or FastAPI. LangChain should orchestrate the RAG pipeline without making the core retrieval implementation dependent on a specific framework.

## **21. Development Roadmap**

### **Phase 1 — Infrastructure**

- Docker Compose.
- PostgreSQL.
- Redis.
- Qdrant.
- FastAPI.
- Python environment and dependency management.
- Database migrations.
- Configuration management.

**Exit criterion:** Backend can connect successfully to all infrastructure services.

### **Phase 2 — Document ingestion**

- Document upload.
- File storage.
- ARQ worker.
- PDF, DOCX, TXT and Markdown parsing.
- Extraction quality assessment.
- Chunking.
- BGE-M3 embeddings.
- Qdrant indexing.
- Processing status and retries.

**Exit criterion:** A document can be uploaded, processed and indexed asynchronously.

### **Phase 3 — Hybrid retrieval**

- Dense retrieval.
- Sparse retrieval.
- Candidate union.
- Raw weighted fusion.
- Workspace and document filtering.
- Retrieval evaluation.
- Cross-lingual regression tests.

**Exit criterion:** Retrieval reproduces the expected benchmark behavior and passes filtering tests.

### **Phase 4 — Conversational RAG**

- LLM integration.
- Context construction.
- Source citations.
- Conversation history.
- SSE streaming.
- Follow-up questions.
- Insufficient-context handling.

**Exit criterion:** Users can ask questions about indexed documents and receive streamed, grounded answers.

### **Phase 5 — Frontend**

- Next.js application.
- Authentication.
- Workspace dashboard.
- Document upload.
- Processing status.
- Chat interface.
- Source references.
- Arabic RTL support.
- Responsive design.

**Exit criterion:** Complete end-to-end user workflow without using the API directly.

### **Phase 6 — Testing and release**

- End-to-end tests.
- Security and ownership tests.
- Retrieval evaluation.
- Load testing.
- Error recovery.
- Docker deployment.
- Documentation.

**Exit criterion:** A stable, deployable MVP.

### **Phase 7 — Post-MVP**

- OCR and scanned documents.
- Advanced table extraction.
- Reranking.
- ColBERT experiments.
- Shared workspaces.
- User feedback.
- Additional languages.
- Agentic research workflows.

## **22. Risks & Mitigation**

| Risk                               | Mitigation                                                |
| ---------------------------------- | --------------------------------------------------------- |
| Poor Arabic PDF extraction         | Quality checks, RTL fixtures and parser fallback          |
| Weak cross-lingual sparse matching | Dense semantic retrieval and evaluated fusion             |
| Hallucinated answers               | Grounded prompts, citations and abstention                |
| GPU memory exhaustion              | Batch limits, controlled concurrency and shared inference |
| Worker failures                    | Retries, timeouts and persistent job state                |
| Duplicate vectors                  | Stable chunk IDs and idempotent indexing                  |
| High LLM costs                     | Context limits and configurable model providers           |
| Cross-user data leakage            | Mandatory ownership checks and vector filters             |
| Excessive MVP scope                | Prioritize ingestion, retrieval and chat                  |
| Framework dependency               | Independent core services and adapters                    |

## **23. MVP Definition of Done**

PolyRAG MVP is complete when a user can:

- Create an account and access a personal workspace.
- Upload supported documents.
- Monitor document processing.
- Query one or multiple indexed documents.
- Ask Arabic questions about English documents.
- Ask English questions about Arabic documents.
- Receive streamed answers.
- Inspect source references.
- Continue an existing conversation.
- Delete documents and their associated vectors.
- Retry failed document processing.

The system must also pass retrieval regression tests, document ownership tests and ingestion failure-recovery tests.

## **24. Final Product Positioning**

**PolyRAG is not simply a chatbot that reads PDFs.**

It is a multilingual document intelligence platform built around experimentally evaluated cross-lingual hybrid retrieval.

Its core differentiators are:

- Arabic-English cross-lingual retrieval.
- BGE-M3 dense and sparse hybrid search.
- Structured document ingestion.
- Source-grounded conversational answers.
- Measurable retrieval quality.
- Modular, scalable architecture.

The initial product should prioritize **retrieval quality, reliable ingestion and trustworthy answers** over adding more AI features.