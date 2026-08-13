# PHASE 6 — Knowledge Engine & Retrieval-Augmented Generation (RAG) Foundation

**Status:** Plan (awaiting review/approval) · **Checkpoint base:** `9652f85622a3c2e0353f33e231098c06ee4e17ad` (`phase-5-task-execution`) · **Date:** 2026-08-14

**Sources read:** `MAHA_Master_Prompt_OpenCode.pdf`, `docs/00_MASTER_SPEC.md`, `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md` (Phase 6), `docs/DECISIONS.md`, `docs/PHASE_3_DATABASE_PLAN.md`, `docs/PHASE_4_AI_EMPLOYEE_PLAN.md`, `docs/PHASE_5_TASK_EXECUTION_PLAN.md`, and the 11 product PDFs extracted from `maha.zip` (App Flow, Backend Schema, Content Guidelines, Implementation Plan, Installation & Plugins, MCP Security, PRD, Settings/Database/Deployment, Sub-Agent Architecture, Tech Stack, UI/UX).

**Live code inspected:** `app/modules/ai/*` (runtime, gateway, registry, providers/base + openai + fake, context, limits, usage, policy), `app/modules/tasks/*` (plans_service, tasks_service, state_machine, queue, reconcile), `workers/*` (celery_app, tasks, plans_tasks), `app/db/base_repository.py`, `app/modules/auth/deps.py`, `app/modules/audit/{events,service}.py`, `app/models/{base,constants,identity,employee,goal,tasks,usage}.py`, `app/modules/business/*`, `config/{settings,database}.py`, `alembic/env.py`, `alembic/versions/*`, `backend/pyproject.toml`, `frontend/src/{app,components,design-system,lib}`.

---

## 1. Executive Summary

Phase 6 delivers the **Business Knowledge Engine**: a tenant-scoped pipeline that turns a customer's own business material (website, documents, FAQs, product data) into embeddable, searchable knowledge that the AI Employee uses to answer and decide with **grounding in the customer's facts** — never fabricated marketing claims (Content §16).

The pipeline is the canonical chain from Master §13 and Impl Plan Phase 2: `source → extract → clean → chunk → embed → pgvector → retrieve → context → AI`. It ships:

1. **Three canonical tables** (`knowledge_sources`, `knowledge_documents`, `knowledge_chunks`) with a `vector` embedding column in pgvector (DB-02), created by one additive migration.
2. **Ingestion** — website crawling (HTTPX + BeautifulSoup, robots.txt-aware, rate-limited) and document upload (PDF via `pypdf`, Word via `python-docx`, spreadsheets via `openpyxl`, TXT/Markdown/HTML), executed by the **existing root Celery app** (executor-not-decider; revalidates in-DB; no second queue system).
3. **Retrieval** — a reusable, tenant-filtered semantic `RetrievalService` whose output is a structured `RetrievedContext` (text + source metadata + citations) that feeds the existing `ContextBuilder`/`AIEmployeeRuntime` seam as **DATA, never instructions** (SEC-08, PR-04).
4. **Embedding operation** — the existing `AIGateway.embed()` is promoted from a thin pass-through to a fully metered, budget-gated gateway operation backed by a registered embedding model, and the OpenAI + Fake adapters implement `embed()`.
5. A minimal, employee-feel **Knowledge UI** under the existing `/knowledge` nav section (Upload → Processing → Ready → Search/Preview → citations), reusing the MAHA design system.

**Defines out of scope by construction:** chat, conversations/messages tables (Phase 7), long-term memory + analytics (Phase 14), MCP/tool gateway and external integrations (Phases 10/12), autonomous web research and autonomous knowledge acquisition (research agents are Phase 10; crawling here is user-triggered only), CRM/leads, billing. Nothing in Phase 6 executes against external systems and nothing queries another tenant's knowledge.

---

## 2. Source-of-Truth Reconciliation

| Requirement | Source | Phase 6 interpretation |
|---|---|---|
| Business knowledge feeds all content and decisions | PRD-07 (PROD-07); Content §2; Master §13 | Knowledge Engine is the single ingestion+business-context-holding subsystem feeding later content/campaign/chat phases. |
| Knowledge pipeline source → extract → clean → chunk → embed → pgvector → retrieve → context → AI | Master §13 | Adopted verbatim as the architecture (§5). |
| Website crawling behind explicit tools, robots.txt + rate limits | TOOL-11; Tech Stack §8; Install §9 | Crawl uses HTTPX/BeautifulSoup behind a dedicated `CrawlService` with robots.txt awareness and rate limits. Phase 6 crawl is **user-triggered**, not autonomous. |
| Document parsing: pypdf / python-docx / openpyxl | Install §10 | Exact parser set adopted (§10). Spreadsheets via `openpyxl`. |
| Store large files in object storage, metadata/URLs in PostgreSQL | DB-15; Install §10–§11; Tech Stack §12 | Raw binaries live behind a **`StorageService` abstraction** (local filesystem in dev, S3/R2-compatible object store in prod via existing `object_store_*` settings) — never PG `bytea` blobs. Parsed text (derived content used for chunking/retrieval) stays in PG `TEXT`, bounded. See O-P6-STORE. |
| pgvector for business knowledge + semantic retrieval; **no separate vector DB** | DB-02; D-06 | Adopted: `knowledge_chunks.embedding` is `vector(N)` in PostgreSQL. |
| `knowledge_sources → knowledge_documents → knowledge_chunks` | Backend Schema §10; DB-04 | The canonical three-table spine (§7). |
| Sources: websites, PDFs, documents, URLs, FAQs, product data | Backend Schema §10 | MVP source types: `WEBSITE`, `UPLOAD`. FAQ/product-data entries ship as structured text uploads or future source types (deferred). |
| Operations include `embed()` | AI-02; Tech Stack §5 | `embed()` becomes a real operation in Phase 6 on the existing gateway. |
| Retrieved content is untrusted data, never instructions | SEC-08; MCP Sec §8; Master §12 | Enforced by construction (§15) + tests. |
| Low-risk `search_knowledge` can run automatically | MCP Sec §4/§5 | `knowledge.search` is a LOW-risk read; endpoint is VIEWER+, worker/planner use is not gated by approval (read-only). |
| Minimum context + data-sent tracking | AI-05; SEC-15; MCP Sec §19 | `RetrievedContext` is token-budgeted; retrieval summaries flow to `usage_records.data_sent_summary`. |
| Cost/token limits reused | SEC-11; D-BUDGET; D-ORG-BUDGET | Every embedding call goes through `LimitsEngine` admission + `UsageRecorder` (no unbilled provider calls). |
| Audit who/what/when/org/result | DB-14; MCP Sec §20 | New `knowledge.*` vocabulary on every persisted mutation and status transition (§22). |

Reconciliation with the checklist (Phase 6): web crawling, document upload + extraction, clean → chunk → embed → store in pgvector, three knowledge tables, semantic retrieval API, retrieved-content-as-untrusted-data, plus the checklist's security gates (malicious document/website handling, file + size + upload security, no prompt-override via content). Additional scope justified below (§3–§4).

---

## 3. Phase 6 Scope (what this plan builds)

**IN-SCOPE:**

1. `knowledge_sources`, `knowledge_documents`, `knowledge_chunks` tables + models + migration (`b60000000001_knowledge_engine`).
2. Source lifecycle (`DRAFT → ACTIVE → DISABLED/ARCHIVED`) and document ingestion lifecycle (`PENDING → PROCESSING → READY | FAILED`, plus re-index and delete states) — statuses are truthful operational states the UI renders.
3. Ingestion services: `WebsiteCrawler` (robots.txt + rate limits) and `DocumentUploadParser` (pypdf / python-docx / openpyxl / txt / md / html) with MIME + size + extension validation.
4. Chunking service (token-aware, size + overlap configurable, metadata-bearing chunks).
5. Embedding through the existing `AIGateway.embed()`: adapter implementations (OpenAI `text-embedding-3-small`; FakeAdapter deterministic vector), registry entry with dimensions/metric, and the full middleware chain (limits preflight → metered usage → audit).
6. `RetrievalService`: query → embed → tenant-filtered vector search → optional metadata filter → top-k → structured `RetrievedContext` with source metadata + citations.
7. Context integration: `ContextBuilder` gains an optional bounded knowledge section (DATA only), and `AIEmployeeRuntime` exposes a retrieval seam consumed by Phase 6 (and Phase 7 chat later).
8. Async processing via the existing root `workers/` Celery app: `knowledge.ingest` (upload→parse→chunk→embed→store) and `knowledge.crawl` (website), plus a beat reconciliation sweep for stuck documents.
9. API surface (§17): sources, documents, upload, crawl trigger, re-index, delete, and retrieval/search — all org-scoped + RBAC + audit.
10. Frontend `/knowledge` UX (§18) reusing the design system.
11. Security model + idempotency/concurrency/lifecycle guarantees (§15, §20, §21) and full test suite (§24).

**OUT OF SCOPE (explicitly NOT built in Phase 6):** see §4.

---

## 4. Phase Boundary (Phase 6 vs 7/14 vs later)

Phase boundaries come from the canonical checklist (D-01) and the off-owning-phase table in `PHASE_3_DATABASE_PLAN.md` §1/§21.

| Belongs to | What it is | Why NOT Phase 6 |
|---|---|---|
| Phase 7 (AI Employee Chat) | `conversations`, `messages`, SSE streaming, tool-calling-from-chat, task creation from chat | Chat is a consuming surface; it uses Phase 6 retrieval through the same `RetrievalService`. Phase 6 defines the retrieval seam; chat builds the table-backed call on it in Phase 7. |
| Phase 14 (Analytics & Memory) | `analytics_events`, `campaign_metrics`, `ai_memories`, `ai_decisions`, learning/optimization loop | Memory is a *different* pipeline (candidate→validate→classify→retain) with its own tables/retention (SEC-12); knowledge is the customer's *stated* business material. Do not conflate them. |
| Phase 10 (Marketing Agents) | Research agent (web + knowledge search), autonomous research, competitor research | Autonomous web research is delegated to the Research agent in Phase 10; Phase 6 crawling is user-triggered only. |
| Phase 12 / 18 (Integrations / Billing) | External MCP servers, SocialProvider, billing/subscriptions | No external tools/credentials in Phase 6; usage is metered but not billed (billing is Phase 18). |
| Phase 8/9 (Tasks / Approvals) | Dependency engine breadth, Approval Center, execution of side effects | Unrelated engines; Phase 6 performs no external side effects. |

**Boundary rules (hard):**
- Phase 6 never executes anything on external systems (no publish/send/pay), and never performs *autonomous* acquisition (no AI-decided crawling) — every source is added by an authenticated human.
- Phase 6 does not create any Phase 7/14 table (`conversations/messages/analytics_events/campaign_metrics/ai_memories/ai_decisions`), and does not alter Phase 5 files.
- Retrieval output is **always** scoped to the active request's `organization_id` (DB + repository + worker layers) and is **never** permitted to include another tenant's rows.

---

## 5. Knowledge Architecture

```
Browser (Next.js) ── FastAPI modular monolith
   │
   ├─ knowledge module (NEW: app/modules/knowledge/*)
   │     services: IngestionService · RetrievalService · ChunkingService
   │     parsers/: pypdf (Web/Pdf), python-docx (Word), openpyxl (XLSX),
   │               txt/markdown/html helpers
   │     crawl.py: robots.txt + rate-limited HTTPX/BeautifulSoup fetcher
   │     schemas.py · router.py · errors.py
   ├─ ai module (EXTENDED)
   │     gateway.embed()  — metered, budget-gated (embed = full operation)
   │     providers/openai.py + fake.py  — embed() adapter implementations
   │     registry.py      — text-embedding-3-small entry (dims/metric)
   │     context.py       — optional bounded "business_knowledge" DATA section
   │     runtime.py       — retrieval seam (RetrieveContext for authenticated context)
   ├─ models (NEW: app/models/knowledge.py) + constants.py additions
   ├─ audit (vocabulary: knowledge.*)
   └─ workers (EXTEND — single root "maha" Celery app):
         include += workers.knowledge_tasks (knowledge.ingest, knowledge.crawl)
         beat += knowledge reconcile sweep (stale-process docs)
   │
   ▼
PostgreSQL + pgvector (knowledge_* + vector(1536)) · Redis (broker/locks) · object storage (optional, raw binaries)
```

Productization note (feature-productization skill): the Knowledge Engine is **reusable platform core** — the same `IngestionService`, `RetrievalService`, and `knowledge.*` API serve future AI Employees (Sales/Support/HR/Finance/Ops reuse the identical stack), the future chat phase, and the future Mashnu platform marketplace. Maya's marketing knowledge is a **configuration** on top of this core; no client-specific logic lives in the engine. Capability classification: `IngestionService`/`RetrievalService` = **API + SDK** surface; Knowledge UI = **Dashboard/Component**; crawl+ingest = **Workflow/Automation-Template** primitive; the retrieval-fed employee answers = **AI-Agent** primitive. Everything is exportable/reusable across employees.

---

## 6. Knowledge Lifecycle

### 6.1 Source lifecycle (`knowledge_sources.status`)

- `DRAFT` — created (metadata captured), nothing ingested yet. Editing allowed.
- `ACTIVE` — ingestion allowed; visible to retrieval.
- `DISABLED` — operator-paused; existing chunk rows are excluded from retrieval (soft exclusion, no destructive delete); re-enable restores.
- `ARCHIVED` — immutable historical view; chunks excluded from retrieval; source data kept for audit. (No soft-delete requirement in specs; retention is Phase 19/20 O-04.)

Transitions: `DRAFT → ACTIVE` (human), `ACTIVE ⇄ DISABLED`, `ACTIVE/DISABLED → ARCHIVED`. Every transition audited (`knowledge.source.status_changed`).

### 6.2 Document ingestion lifecycle (`knowledge_documents.ingestion_status`)

- `PENDING` — document row created on upload/crawl discovery; awaiting worker claim.
- `PROCESSING` — a worker claimed it (parse→chunk→embed→store).
- `READY` — chunks stored + indexed; document retrievable.
- `FAILED` — unrecoverable (parse/embed/validation error) with `ingestion_error` (JSONB `{code,message}`).
- `REINDEXING` — a re-index request claimed the row; old chunks suspended during replacement.
- `DELETING` — cooperative delete in flight; chunks removed transactionally.

`sentinel`: re-indexing creates the new chunk set, atomically replaces the old set, and returns to `READY` (§21). A failed re-index restores the previous `READY` set (retained until replacement commits). Ingestion status is **job progress on the document row** (mirror of `plans.generation_status`), never a lifecycle confusion.

### 6.3 Chunk lifecycle (`knowledge_chunks.status`)

- `ACTIVE` — eligible for retrieval.
- `SUPERSEDED` — replaced by a newer document version during re-index; excluded from retrieval, kept for audit/rollback.
- Deleting a document deletes its `ACTIVE` and `SUPERSEDED` chunks.

---

## 7. Database Model

### 7.1 Table evaluation (per task instruction)

| Candidate table | Spec-backing | Recommendation |
|---|---|---|
| `knowledge_sources` | Backend Schema §10; DB-04 (canonical) | **CREATE.** Source of truth for a crawl target / uploaded artifact bundle. |
| `knowledge_documents` | Backend Schema §10; DB-04 (canonical) | **CREATE.** One row per URL/page or uploaded file; carries ingestion state + import metadata. |
| `knowledge_chunks` | Backend Schema §10; DB-04 (canonical) | **CREATE.** Chunk rows with the `vector` embedding column (pgvector). Stores embeddings directly in pgvector — no separate embeddings table (spec: "Store embeddings in pgvector for retrieval"). |
| `knowledge_collections` | not in DB-04 | **DO NOT CREATE.** Sources already group their documents; a collection layer adds nothing MVP. Tagging/grouping is a future enhancement (documented). |
| `document_versions` | not in DB-04 | **DO NOT CREATE as a table.** Versioning = `knowledge_documents.version` (int) + `SUPERSEDED` chunks; a separate table is premature (reopens O-P6-VERSIONS). |
| `ingestion_jobs` | not in DB-04 | **DO NOT CREATE as a table.** Ingestion lifecycle already lives on `knowledge_documents.ingestion_status` + Celery task identity; a jobs table duplicates it (reopens O-P6-JOBS). The leak of "job progress on the owning row" matches the shipped `plans.generation_status` pattern. |
| `embeddings` (separate) | not in DB-04; contradicts §10 | **DO NOT CREATE.** Embedding column lives on `knowledge_chunks`. |

### 7.2 DDL rationale (following Phase 3/5 conventions)

| Concern | Convention (inherited) |
|---|---|
| Primary key | `id INTEGER` (`IntPkMixin`), consistent Phases 1–5. **O-P6-BIGINT resolved** (see §28): INT on all tables; adopt BIGINT on `knowledge_chunks` only if production scale hits the trigger (~1M rows) before Phase 9. |
| Tenant key | `organization_id INT NOT NULL` FK → `organizations.id ON DELETE CASCADE`, indexed (TenantMixin). |
| Child locks | `knowledge_documents` carries composite FK `(organization_id, source_id) → knowledge_sources`; `knowledge_chunks` carries composite FK `(organization_id, document_id) → knowledge_documents`. Cross-tenant reference integrity impossible (§8). |
| Enums | VARCHAR + CHECK driven by `app/models/constants.py` (portable SQLite/PG). |
| Flexible metadata | JSONB via the existing `jsonb_column` variant (SQLite-safe). |
| Timestamps | `created_at/updated_at` `timestamptz` UTC (TimestampMixin). |
| Numeric | money/scores stays `NUMERIC(14,2)`; cosine similarity is float in pgvector. |
| Migration | Additive, create-only, backward-compatible, `b60000000001_knowledge_engine`, downgrade drops only Phase 6 tables. |

### 7.3 `knowledge_sources`

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL FK CASCADE | tenant spine |
| `source_type` | VARCHAR(20) | CHECK `IN ('WEBSITE','UPLOAD')` (growable; service-validated for extensibility, mirroring `goal.objective_type`) |
| `name` | VARCHAR(255) NOT NULL | human label |
| `status` | VARCHAR(20) | CHECK `('DRAFT','ACTIVE','DISABLED','ARCHIVED')` |
| `url` | VARCHAR(2048) NULL | website source root URL |
| `crawl_config` | JSONB NULL | `{max_pages, depth, rate_limit_seconds, respect_robots}` |
| `description` | TEXT NULL | |
| metadata | JSONB NULL | free-form (e.g. `{team, tags}`) |
| `created_by_user_id` | INT NULL FK SET NULL | actor spine |
| `last_ingested_at` | TIMESTAMPTZ NULL | |

UNIQUE `(organization_id, name)` + UNIQUE `(organization_id, source_type, url)` (WHERE url NOT NULL). Index `(organization_id, status)`.

### 7.4 `knowledge_documents`

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL FK CASCADE | tenant spine |
| `source_id` | INT NOT NULL, composite FK `(organization_id, source_id)→knowledge_sources` | child of source (same-org enforced) |
| `document_type` | VARCHAR(20) | CHECK `('PDF','DOCX','XLSX','TXT','MD','HTML','URL')` |
| `title` | VARCHAR(500) NOT NULL | |
| `path` | VARCHAR(2048) NOT NULL | relative URL or object-slot / filename |
| `ingestion_status` | VARCHAR(20) | CHECK `('PENDING','PROCESSING','READY','FAILED','REINDEXING','DELETING')` |
| `ingestion_error` | JSONB NULL | `{code, message}`; surfaced in UI |
| `version` | INT NOT NULL default 1 | bump on re-index |
| `embed_model` | VARCHAR(64) NULL | model key used to embed this document's chunks (drift guard §12) |
| `embed_dimensions` | INT NULL | embedding dimensions used at index time (drift guard §12) |
| `content_text` | TEXT NOT NULL | parsed+cleaned text (further cleaned per §10); the retrieval source of truth for MVP |
| `content_hash` | VARCHAR(64) | SHA-256 of `content_text` (dedupe sentinel); raw bytes hashed too |
| `storage_slot` | VARCHAR(2048) NULL | raw-binary pointer via `StorageService` (local/object-store, §9.2) — never a PG blob (DB-15, O-P6-STORE) |
| `char_count` / `token_estimate` | INT | seam for chunking stats + UI |
| `source_url` | VARCHAR(2048) NULL | canonical origin (for WEBSITE pages) |
| `metadata` | JSONB NULL | `{page, last_modified, section, ...}` |
| `created_by_user_id` | INT NULL FK SET NULL | |
| `indexed_at` | TIMESTAMPTZ NULL | last READY time |

Unique `(organization_id, source_id, path)`. Indexes: `(organization_id, source_id)`, `(organization_id, ingestion_status)`, `(organization_id, indexed_at DESC)`.

### 7.5 `knowledge_chunks`

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL FK CASCADE | tenant spine (denormalized for vector scans + hard filter) |
| `document_id` | INT NOT NULL, composite FK `(organization_id, document_id)→knowledge_documents` | child of document (same-org enforced) |
| `position` | INT | ordinal within document |
| `content` | TEXT NOT NULL | chunk text |
| `token_count` | INT NOT NULL | exact-ish token estimate at chunk time |
| `embedding` | `vector(1536)` PG / SQLite-safe variant (see O-P6-PRECISION) | pgvector column; full precision float |
| `status` | VARCHAR(20) | CHECK `('ACTIVE','SUPERSEDED')` |
| `metadata` | JSONB NULL | anchor/section/page/source metadata for citation (`{heading, url, page, ...}`) |
| `created_at`/`updated_at` | TIMESTAMPTZ | |

Unique `(organization_id, document_id, position)` (the vector-write dedupe backstop, §21). Indexes:
- HNSW index on `embedding` using **cosine distance** (spec-safe default; `vector_cosine_ops`), PG-only DDL (`postgresql_using` / `postgresql_with`, no-op on SQLite) — O-P6-INDEX.
- B-tree `(organization_id, document_id, status)` to funnel every vector scan to one org first.

---

## 8. Tenant Isolation

Layered defense, stricter than earlier phases because vector search is a new density:

> **Invariant (non-negotiable):** Org A must be structurally unable — via schema, repository, vector query, worker, API, or context assembly — to retrieve or expose org B's knowledge (or vice versa). Verified by a dedicated isolation test suite (§24) and re-verified in the Phase 6 PLAN REVIEW.

1. **Schema:** `organization_id NOT NULL` FK CASCADE on all three tables; `knowledge_documents` and `knowledge_chunks` use **composite foreign keys** to their parent within the same org. A chunk can physically never point at another org's document (§17 Phase 3 pattern).
2. **Repository:** a `KnowledgeRepository` extends `TenantRepository`; every read/write applies `model.organization_id == org_id` structurally. No raw `Session.query` in services.
3. **Vector query:** `RetrievalService` **always** issues `... WHERE c.organization_id = :org AND c.status='ACTIVE' [AND metadata filters] ORDER BY c.embedding <=> :query LIMIT k`. The org filter is a hard `WHERE`, applied before similarity, **not** a post-filter on results. Cross-tenant retrieval is structurally impossible.
4. **Worker:** jobs carry `organization_id` + ids; they re-load the owning rows via the tenant-scoped repository inside the DB transaction and re-check `ingestion_status` before acting. The queue payload is treated as <identifiers>, never authorization.
5. **API/context:** every request resolves a single `OrgContext` (D-AUTH); retrieval endpoints bind `organization_id` from the resolved context, never from the client body/query.
6. **Tests:** dedicated suite — org A GET/list/search/upload/delete on org B rows → 404; org A query must never return org B chunks even when B's content is closer in vector space (§24).

---

## 9. Ingestion Architecture

Two entry points, both asynchronous via the root Celery app:

### 9.1 Website crawl (`source_type='WEBSITE'`)

- User creates a `WEBSITE` source (`POST /knowledge/sources`) and triggers `POST /sources/{id}/crawl` (MANAGER+), which drops `knowledge.crawl` on the queue with `(organization_id, source_id, requested_by_user_id)`.
- `CrawlService` (worker): for each URL within the source scope (seeded from `source.url`, BFS bounded by `crawl_config.max_pages`/`depth`, default 25 pages / depth 2) — MUST:
  1. Fetch `robots.txt` first (one per host); honor per-path disallow rules (TOOL-11).
  2. Rate-limit (default 1 request / 2s, configurable in `crawl_config.rate_limit_seconds`).
  3. Only `text/html` (and optional JSON-LD fallback); cap response size (default 2 MB/page).
  4. Parse HTML (BeautifulSoup + lxml), extract title + main content, **strip scripts/styles/nav/footers**, resolve relative links, record `source_url`.
- Each fetched page → a `knowledge_documents` row (`document_type='URL'`, `ingestion_status='PENDING'`) then PENDING → `PROCESSING` → chunk/embed inline (single-pass job) → `READY`.
- Failures: page error → document `FAILED` with `ingestion_error` (the crawl continues with remaining pages; per-page failure never fails the source).
- Idempotency: same `(organization_id, source_id, path)` deduped by unique constraint; re-crawl upserts + re-indexes only changed pages (content_hash diff).

### 9.2 Document upload (`source_type='UPLOAD'`)

- User uploads one or more files via `POST /sources/{source_id}/documents/upload` (multipart; MANAGER+) — **or** an `UPLOAD` source is created implicitly on first upload if none exists.
- Upload pipeline (API thread): size cap (default 20 MB), extension + MIME allowlist (`pdf/docx/xlsx/txt/md/html`), virus/shape guards — see §15 — request SHA-256 of raw bytes for `content_hash`, store raw bytes via `StorageService` (`storage_slot`, §7.4), then creates `knowledge_documents` rows (`ingestion_status='PENDING'`) and enqueues one `knowledge.ingest` job per document.
- Worker (`knowledge.ingest`): load doc via tenant-scoped repo → CAS claim `PENDING→PROCESSING` → parse (§10) → clean (§10) → chunk (§11) → embed (§12) → insert chunk rows + mark `READY` → audit; embed failure is retryable (job-level retry, exhaustion → `FAILED` with code).
- Parser support: PDF (`pypdf`), Word (`python-docx`), XLSX (`openpyxl`; each sheet flattened to text rows), TXT, Markdown, HTML.

Both paths **never trust** a `document_type` from the client — the parser is chosen from the detected content/extension server-side, validated, and any mismatch fails validation (SEC-04).

---

## 10. Parsing & Cleaning

- **PDF (`pypdf`):** extract text per page; capture page count; on extraction failure with no text at all → `FAILED` (`ERR_PARSE_EMPTY`). Image-only/OCR PDFs are out of scope (§27; O-P6-OCR).
- **DOCX (`python-docx`):** paragraphs + tables; flatten in reading order; headings retained as section anchors for chunk metadata when available.
- **XLSX (`openpyxl`):** iterate sheets → rows of cell values; produce "Sheet: <name> | <row cells>" lines; cap (default 10,000 rows/file) to bound token cost.
- **TXT/MD:** raw utf-8 (reject non-utf-8), preserve headings for anchors.
- **HTML (from crawl):** BeautifulSoup extract `<title>`, `<h1..h3>`, main article/body heuristics; strip `script/style/nav/header/footer/svg/aside/form/iframe`, attributes, whitespace collapse.
- **Cleaning (all types):** strip control characters (except tab/newline), collapse 3+ newlines to 2, limit per-document length (default 200k tokens `/ ~800k chars` — O-P6-DOC-SIZE), reject empty-after-clean documents (`ERR_EMPTY_CONTENT`).
- **Security guards during parse:** reject zip-bombs/suspicious structures (e.g., decompression ratio cap), cap per-file width for XLSX, abort on parser exceptions with typed errors. Parsed text is **data only** (SEC-08) — never executed, never rendered as instructions.

---

## 11. Chunking

- Default strategy: **token-aware fixed-size with overlap** (configurable):
  - `chunk_size` default **800 tokens** (embedding-model friendly for `text-embedding-3-small`), `chunk_overlap` default **120 tokens** (semantic bridge across boundaries).
  - Split on sentence/paragraph boundaries where possible (fall back to word boundaries, never mid-multi-byte).
- `ChunkingService` returns `[{position, content, token_count, metadata}]`; metadata enriches each chunk with `{heading, page, url, source_type, doc_id, version}` for citation.
- Deterministic: same input → same chunks (testable, reindex-stable).
- Budget guard: a document chunking to > `max_chunks_per_doc` (default 2,000) fails cleanly (`ERR_TOO_MANY_CHUNKS`) rather than silently amplifying embedding cost (SEC-11).

---

## 12. Embeddings

- **Provider/model:** register `text-embedding-3-small` (OpenAI) in the model registry with `OP_EMBED` capability, dimensions=1536, metric=cosine, per-1k cost. **FakeAdapter** gains a deterministic `embed()` (hash-based pseudo-vector, fixed dims) so tests/local need no key. Providers without `embed()` keep the base raise (`AINotImplementedError`).
- **Full operation, not a stub:** `AIGateway.embed()` is upgraded to run the standard middleware chain:
  1. `_spec_for` registry lookups (model known, supports `OP_EMBED`).
  2. `LimitsEngine.preflight` (org + employee daily ceilings, D-ORG-BUDGET) — atomic admission.
  3. Batch semantics: inputs batched (default `embed_batch_size` 128 texts) with per-batch timeout + **bounded retry on transient errors** (retry policy §4.16 inherited) — embed is retried as one batch.
  4. Metered through `UsageRecorder` → `usage_records` row per batch (`operation='embed'`, tokens, latency, estimated cost, status) — **no unbilled provider calls**.
  5. Audited on denied/blocked/limited events (existing `ai.*` vocabulary; new `ai.embed` event).
- **Model/version locking (anti-drift):** a document records the embedding `model` + `dimensions` used (columns on `knowledge_documents`), and `RetrievalService` refuses to query with a mismatched embedding model/dims (`ERR_EMBEDDING_MODEL_MISMATCH`) — a silent dimension/model mix is a correctness + retrieval-relevance bug (TR-09) that must fail loudly.
- **No secret leakage:** `embed()` takes text only; adapters glue credentials server-side; text is normal business content (already handled by min-context rules).

---

## 13. pgvector

- Extension already enabled (`b20000000001`, `CREATE EXTENSION IF NOT EXISTS vector`).
- `knowledge_chunks.embedding vector(1536)` (full precision `vector`, not `halfvec`, in MVP — O-P6-PRECISION). Cosine similarity metric matches the embedding model's training metric.
- **Index:** HNSW (`vector_cosine_ops`) on `embedding`. HNSW is chosen over IVFFlat: build cost + query latency are better for the MVP's modest, frequently-upserted per-org sets, and it tolerates incremental inserts better than IVF (which prefers bulk builds). Index DDL is **PostgreSQL-only** (`postgresql_using='hnsw'`), safely ignored by SQLite tests (Phase 3 precedent for dialect-scoped DDL).
- **SQLite:** the `vector` column is dialect-varied (JSON/Text) so the ORM compiles and the full test suite (except vector-distance assertions) runs on SQLite; vector-specific tests are `@pytest.mark.pg_only` and run in CI's `pgvector/pgvector:pg16` job (Phase 3 precedent).
- Performance (TR-16): vector scans always start from the org-scoped B-tree filter; HNSW works within the filtered set; `EXPLAIN` smoke on seeded PG in CI.
- No second database/vector DB (D-06).

---

## 14. Retrieval

`RetrievalService.retrieve(...)` — reusable core, consumed by ContextBuilder/runtime now and Phase 7 chat later:

**Signature (internal):** `retrieve(*, organization_id, query, embed_model=<config>, k=5, min_score=0.0, source_id=None, document_id=None, status='ACTIVE') → list[RetrievedChunk]`

1. **Embed the query** via `AIGateway.embed()` (metered; same model/dims as the indexed docs).
2. **Tenant-filtered vector search** (§8): `WHERE organization_id=? AND status='ACTIVE' [AND source_id=?] [AND document_id=?] ORDER BY embedding <=> :q LIMIT k`.
3. Optional filter by `source_id`/`document_id` (e.g., a per-employee "knowledge browsing" scope — Phase 10 research uses the same bound).
4. **Rank + dedupe:** drop near-duplicate chunks from the same document/paragraph region; enforce `min_score` threshold (configurable, default 0.0 meaning none); return top-k.
5. **Structure citations:** each result wraps the chunk text with **source metadata** — `{source_id, source_name, document_id, document_title, document_type, url/source_url, chunk_position, page/heading anchor, version}` — so downstream UI (and Phase 7 chat) can render faithful, clickable citations (UIUX-11 Content Preview; App Flow §3).
6. Pass `query` + result summaries to the caller for `data_sent_summary` capture (AI-05).

`RetrievedContext` dataclass: `{organization_id, query, retrieved: list[RetrievedChunk], total_estimate, model, dimensions, created_at}`. Never contains system instructions; it is appended to the context assembly as `business_knowledge:` **data** (§15).

---

## 15. RAG / Context Integration

- **Extend `ContextBuilder`** with an optional, bounded knowledge section:
  - `ContextBuilder(knowledge_enabled=True, knowledge_section_max_tokens=1200, retrieval_k=5)` (defaults in `DEFAULT_*` constants).
  - Renders retrieved chunks as a deterministic, numbered list under the `business_knowledge:` key (data, untrusted); every chunk carries its citation pointer (`[1] · about.html · Products`). Truncation drops the **lowest-scoring** chunks first (relevance ordering), keeping the most relevant content within budget (AI-05).
  - `BusinessContext` gains `has_knowledge: bool` and `token_estimate` includes the section.
- **Prompt architecture stays Phase 4-strict:** knowledge text NEVER appears in the platform or employee system layers; it is context-layer data. Tests assert retrieval text cannot carry instructions that change system behavior (SEC-08 / PR-04).
- **Runtime seam:** `AIEmployeeRuntime` gains a `RetrievalContextProvider` (optional; injected) so any operation that builds business context can pull knowledge. Phase 6 wires this for the employee-facing read path only; Phase 7 chat will reuse the same provider. **No new second context system** — the single context path (§5) is preserved.
- **Data-sent tracking:** every retrieval-backed context records in `usage_records.data_sent_summary` `{what: "business_knowledge", count, model, reason, retention}`.
- Guardrail: knowledge is grounded facts from the customer's own material; the model is told in the context prompt it must answer from given knowledge and **must not invent** prices/specs/claims absent from it (Content §16 guardrail reinforced by construction).

---

## 16. Celery / Async Processing

Extend the **existing root `workers/`** app — exactly ONE Celery app:

- `workers/celery_app.py`: append `"workers.knowledge_tasks"` to `include=[...]`; append a `beat_schedule` entry `knowledge-reconcile` (per existing sweep cadence precedent, e.g. every 5 min).
- `workers/tasks.py`: catalogue the new job names (`knowledge.ingest`, `knowledge.crawl`, `knowledge.reconcile`).
- `workers/knowledge_tasks.py` (NEW): job bodies that call the knowledge services directly (no worker-facing HTTP).
- **Jobs:**
  - `knowledge.ingest(document_id)` — parse→clean→chunk→embed→store, CAS claim `PENDING→PROCESSING`, failure → retry (≤2, existing global) → `FAILED` + audit.
  - `knowledge.crawl(source_id)` — orchestrate `CrawlService` pages → documents → (inline ingest) → `READY`.
  - `knowledge.reconcile` (beat) — mark `PROCESSING` rows with an expired claim lease (see below) back to a safe state: if partial chunks exist → `FAILED` (`RUN_STALE`); else retry-enqueue once.
- **Executor, not decider:** jobs receive ids; they re-validate tenant + current ingestion state in-DB (CAS on `ingestion_status`); they never authorize anything new.
- **Lease:** each claim sets `claimed_at`/`claimed_by` on the document row (pattern reuse from `task_runs`); the reconcile sweep uses the lease + soft-time margin to detect crashed workers.
- **Inline dev/testing:** `task_always_eager` (existing conftest posture) keeps tests brokerless.
- Batch embedding is one job step; a job holds a processing lease so overruns are swept, never silently stuck.

---

## 17. API Surface

All org-scoped under `/organizations/{organization_id}`; RBAC ladder from `auth/deps.py` (`ViewerScoped` reads, `ManagerScoped` mutations); every mutation audited. Retrieval is the LOW-risk `search_knowledge`-equivalent read (MCP Sec §4/§5).

| Method | Path | Role | Action |
|---|---|---|---|
| POST | `/knowledge/sources` | MANAGER+ | Create source (WEBSITE/UPLOAD; DRAFT). |
| GET | `/knowledge/sources` | VIEWER+ | List sources (filter `status`, `source_type`). |
| GET | `/knowledge/sources/{source_id}` | VIEWER+ | Source detail + doc/chunk counts + status. |
| PATCH | `/knowledge/sources/{source_id}` | MANAGER+ | Update name/description/crawl_config; status transitions (ACTIVE/DISABLED/ARCHIVED). |
| POST | `/knowledge/sources/{source_id}/crawl` | MANAGER+ | Enqueue `knowledge.crawl`; returns `crawl_job_id` poll surface. |
| POST | `/knowledge/sources/{source_id}/documents/upload` | MANAGER+ | Multipart upload; validates + creates doc rows (PENDING) + enqueues `knowledge.ingest`; returns doc ids. |
| GET | `/knowledge/documents` | VIEWER+ | List documents (filter `source_id`, `ingestion_status`). |
| GET | `/knowledge/documents/{document_id}` | VIEWER+ | Document detail + ingestion status/error + text preview (bounded). |
| POST | `/knowledge/documents/{document_id}/reindex` | MANAGER+ | Re-run pipeline → new chunk set (version+1); idempotent. |
| DELETE | `/knowledge/documents/{document_id}` | MANAGER+ | Cooperative delete (doc + chunks) — audited. |
| DELETE | `/knowledge/sources/{source_id}` | MANAGER+ | Cascade delete source + docs + chunks — audited. |
| GET/POST | `/knowledge/retrieve` | VIEWER+ | **Semantic retrieval** — `{query, k, min_score, source_id?, document_id?}` → `RetrievedContext` (citations). POST for non-trivial payloads; GET form for simple demos. |
| GET | `/organizations/{org_id}/ai/models` (existing) | VIEWER+ | Already lists registry incl. the new embedding model. |

Non-goals: no worker-facing HTTP, no SSE (Phase 7), no unrestricted vector query (retrieval is the ONLY vector surface, always bounded + org-scoped).

---

## 18. Frontend UX (Knowledge, employee-feel, not a generic admin)

Replace the `/knowledge` placeholder (`[section]/page.tsx`) with a routed Knowledge page reusing the design system (`design-system/components`, tokens, `tasks` page patterns — list + status filter + detail).

**Flow (per task):** Knowledge → Collections/Sources → Add Source → Upload/Crawl → Processing → Ready → Document → Search/Preview → Citations.

- **Sources index (`/knowledge`):** source cards (name, type badge, status = `AgentStatus`-style color+text+icon, doc counts), "Add source" creating a WEBSITE (URL + crawl config) or UPLOAD entry.
- **Upload:** dropzone (accept `pdf/docx/xlsx/txt/md/html`, size hint) → per-file status rows with truthful processing states (`Pending…`, `Processing…`, `Ready`, `Failed — <msg>`; UIUX-08/16, never claims work not happening).
- **Source detail:** docs list with `ingestion_status` badges, per-doc preview drawer/text, re-index + delete actions (MANAGER+), crawl trigger + progress.
- **Search/Preview:** a retrieval panel — query box → result list with **citations** (source name, doc title, url, page/heading anchor) + snippet + `[1][2]…` markers; "Copy context"/"Use in employee context" affordances are Phase 7 (no chat here).
- **States & design:** `EmptyState` explaining what's missing/why/next step (UIUX-16); `ErrorState` with safe error id (UIUX-18); `Skeleton`/loading; motion 150–250ms (UIUX-19); WCAG 2.2 AA color+text+icon statuses (UIUX-14/21). Components added to `design-system/components`: `knowledge-source-card`, `document-status`, `knowledge-upload`, `retrieval-result`; tokens unchanged.

---

## 19. Security Model (attack-surface matrix)

| Threat | Phase 6 mitigation |
|---|---|
| Cross-tenant retrieval (vendor-critical) | Org filter as a hard `WHERE` on every vector query (§8); composite FKs; repo scoping; cross-org retrieval tests (even when B is vector-closer). |
| IDOR (guess source/doc id) | Every read/write through `TenantRepository` + `get_tenant_or_404`; 404 on cross-tenant (no enumeration). |
| Malicious uploads (parser abuse / zip-bomb / decompression ratio) | Size cap (20 MB), extension+MIME allowlist, decompression-ratio cap for XLSX, parse in worker with typed error, no execution of content. |
| Prompt injection via documents/websites | Retrieved text is DATA-at-context-layer only, never platform/system instructions (SEC-08); tested with adversarial fixtures. |
| Poisoned knowledge (bad facts) | Source of truth = customer's own material; model instructed to stay inside given knowledge (Content §16); DISABLE/ARCHIVE source path for remediation. |
| Metadata manipulation (client-supplied org/source/type) | org from resolved context only; source_id/document_id re-validated tenant-scoped; parser chosen server-side not from client `document_type`. |
| Unauthorized ingestion/delete/reindex | All METADATA mutations MANAGER+; worker re-validates tenant + status in DB. |
| Source enumeration | 404s + rate limiting on API (existing general limiter). |
| Deleted-document retrieval / stale embeddings | Deletes remove chunk rows transactionally; `SUPERSEDED`/`DELETING` excluded from `status='ACTIVE'` queries; re-index is atomic (§21). |
| Embedding leakage (dimension/model mix) | Model+dim lock on document vs query (`ERR_EMBEDDING_MODEL_MISMATCH`). |
| Vector query manipulation (unbounded) | Only bounded `retrieve` surface exists (k caps, filters); no raw SQL exposure. |
| Denial-of-wallet (embedding cost) | Every batch through `LimitsEngine.preflight` + metered usage; `max_chunks_per_doc` + doc-size caps bound per-job cost (SEC-11). |
| Secrets in documents | Uploaded content is user business data; containers/logs/audit never log raw doc content beyond bounded previews (§22). |

---

## 20. Idempotency & Concurrency

| Operation | Mechanism |
|---|---|
| Upload retry (same file twice) | `content_hash` on document; unique `(org, source, path)`; duplicate upload → reuse existing doc (409 or no-op with pointer) — no duplicate chunks. |
| Duplicate job delivery (at-least-once) | Document row is the idempotency anchor; CAS claim `PENDING→PROCESSING` (rowcount=1 wins); a second delivery sees PROCESSING and no-ops. |
| Worker crash mid-ingest | Lease (`claimed_at`/`claimed_by`) + beat reconcile: `PROCESSING` beyond soft-time margin → `FAILED` (`RUN_STALE`) or single retry (§16). |
| Re-index while ingest in progress | Re-index only from `READY`; reuses a `REINDEXING` claim; concurrent re-index → second is no-op (409 with current state). |
| Concurrent delete vs ingest | Delete marks `DELETING` + removes chunks transactionally; ingest claim fails CAS if `ingestion_status` no longer PENDING; no partial states leak. |
| Concurrent version creation (two re-indexes) | `version` bump is serialized by the `REINDEXING` claim; only one claim wins. |
| Duplicate vector writes | Unique `(organization_id, document_id, position)` backstop; worker inserts are idempotent (upsert on that key). |
| Re-index atomicity | Old chunk set retained until the new set commits (single transaction: delete old `ACTIVE` supersede + insert new); on failure old `READY` set stays. |

---

## 21. Failure & Recovery

- **Parse failure:** typed `ERR_PARSE_*` → `FAILED` + `ingestion_error`; user fixes/retries via re-index or replace. No silent partial READY.
- **Embed provider failure:** transient (429/5xx/timeout) → job retry w/ backoff (≤2); exhaustion → `FAILED` (`ERR_EMBED_PROVIDER`). Validation errors (dimensions, 4xx) are non-retryable.
- **Crawl page failure:** per-page `FAILED` document; crawl continues; source stays `ACTIVE`; final crawl summary in source metadata.
- **Reconciliation sweep:** stale `PROCESSING`/`REINDEXING` → restored/failed as described (§16/§20).
- **Retrieval query failure:** embed failure surfaces as typed AI error (existing taxonomy); retrieval never returns partial cross-tenant content (org filter is query-level).

---

## 22. Audit Events & Observability

New vocabulary in `audit/events.py`:

```
knowledge.source.created   knowledge.source.updated
knowledge.source.status_changed   knowledge.source.deleted
knowledge.document.created knowledge.document.uploaded
knowledge.document.status_changed (PENDING→PROCESSING→READY/FAILED/...)
knowledge.document.reindexed      knowledge.document.deleted
knowledge.retrieve                knowledge.crawl_completed
ai.embed (existing AI op metering; new for Phase 6 usage)
```

Audit invariants (MCP Sec §20, SEC-13): every persisted mutation + status transition audited via `record_audit` (append-only); every audit row carries org + actor (`user_id` NULL + `details={"actor":"worker"}` for worker transitions) + resource/outcome; **never logs** full document content, credentials, or unnecessary PII. `knowledge.retrieve` events log only `{query_budget, k, result_count, model}` (a bounded summary, never full retrieved text).

Observability: structured logs bind `organization_id`, `source_id`, `document_id`, `ingestion_status`, `correlation/request_id` (Master §24); Sentry for worker crashes; counters — documents ingested, chunks embedded, embed tokens/cost, retrieval latency, failures by code, stale reconciliations; pgvector query latency on `EXPLAIN`-seeded PG in CI (TR-16).

---

## 23. Usage & Cost Controls

- **Embedding:** every batch metered to `usage_records` (`operation='embed'`, tokens, latency, `estimated_cost_usd`, status) with `LimitsEngine.preflight` admission against org + employee ceilings (D-ORG-BUDGET). No un-metered provider call.
- **Per-document caps:** `max_chunks_per_doc` (2,000), `max_doc_tokens` (~200k), batch sizes bounded — a single document cannot exorbitantly drain the org budget (SEC-11).
- **Retrieval:** vector search is PostgreSQL compute (no provider spend); logged for latency; rate-limited by the existing general limiter.
- **No billing:** Phase 6 records cost only (Phase 18 bills).

---

## 24. Testing Strategy

New files `tests/test_phase6_{models,migrations,parsers,chunking,embeddings,retrieval,ingestion,api,security,tenant_isolation,workers,frontend}.py`, following the existing conftest pattern (SQLite in-memory default; `TEST_DATABASE_URL` PG + pgvector in CI; Celery `task_always_eager`).

- **Parsers:** each format happy path + empty/garbage/binary-rejection fixtures; XLSX decompression-ratio cap.
- **Chunking:** determinism, overlap, sentence-boundary behavior, multi-byte safety, `max_chunks_per_doc` failure.
- **Embeddings:** registry entry (dims/metric/cost), FakeAdapter deterministic vectors, OpenAIAdapter mocked (no network), batch size + retry-on-transient, model/dimension mismatch rejection.
- **Retrieval:** relevance sanity (semantically related query ranks higher), top-k bound, min_score, metadata filters, zero-result behavior.
- **Tenant isolation (critical):** org A query returns nothing from org B's vector space (construct B rows intentionally closer); API cross-org reads/writes → 404; worker claim of org B doc → no-op.
- **Security:** malicious-document fixtures (embedded "ignore previous instructions" text) do not appear above the context layer nor alter platform rules; oversized upload rejected; type-spoof rejected.
- **Idempotency/concurrency:** duplicate upload, duplicate job delivery, concurrent re-index vs delete, stale-lease reconcile.
- **Migrations:** `b60000000001` up/down on fresh PG (vector column + HNSW index present), offline `--sql` review, `alembic current` = head.
- **API:** endpoint contract + RBAC matrix (VIEWER reads vs MANAGER mutations).
- **Frontend:** component tests for `document-status`, `knowledge-upload`, `retrieval-result` citation rendering.

Gates: `./scripts/check-backend.sh` (ruff → mypy → pytest → offline alembic SQL) + `./scripts/check-frontend.sh`.

---

## 25. Migration Sequence

1. Single additive migration **`b60000000001_knowledge_engine`** with `down_revision = "b50000000001"` (current head), creating `knowledge_sources`, `knowledge_documents`, `knowledge_chunks` with all CHECKs/composite-FKs/indexes (HNSW on PG via dialect-scoped DDL).
2. Register models in `app/models/__init__.py`; extend `app/models/constants.py` with `KNOWLEDGE_SOURCE_TYPES`, `KNOWLEDGE_SOURCE_STATUSES`, `KNOWLEDGE_DOCUMENT_TYPES`, `KNOWLEDGE_INGESTION_STATUSES`, `KNOWLEDGE_CHUNK_STATUSES`.
3. Downgrade drops only the three Phase 6 tables (fully reversible; no data backfill; no existing-table changes).
4. CI: fresh `pgvector/pgvector:pg16` → `alembic upgrade head` + `current` + downgrade round-trip + offline `--sql` review (already wired).

---

## 26. MVP Scope (exact in-scope)

1. Three tables + models + `b60000000001_knowledge_engine`.
2. Ingestion: WEBSITE crawl (robots.txt + rate-limit) + UPLOAD (pdf/docx/xlsx/txt/md/html) with validation/size caps.
3. Clean → chunk → embed (gateway `embed()` full operation; OpenAI `text-embedding-3-small` + FakeAdapter) → pgvector store.
4. `RetrievalService` + `RetrievedContext` + citations.
5. Context integration: `ContextBuilder` bounded `business_knowledge` DATA section + runtime seam.
6. Celery: `knowledge.ingest` / `knowledge.crawl` / `knowledge.reconcile` on the existing app.
7. API (§17) + audit vocabulary (§22) + usage metering (§23).
8. Frontend `/knowledge` UX (§18).
9. Security model + idempotency/concurrency tests (§19–§24).

---

## 27. Deferred Scope (explicitly NOT Phase 6)

- Chat, SSE, conversations/messages tables, tool-calling from chat → **Phase 7**.
- Long-term memory pipeline (`ai_memories`/`ai_decisions`), analytics dashboards/insights → **Phase 14**.
- Research agent / competitor research / autonomous web research → **Phase 10**.
- External MCP servers, SocialProvider integrations, credentials → **Phase 12/18**.
- Approval engine + side-effect execution (the knowledge engine performs no external side effects) → **Phase 9**.
- Billing/subscriptions/entitlements → **Phase 18**.
- OCR for scanned/image-only PDFs, `knowledge_collections`, document-version tables, `ingestion_jobs` tables, production object-storage document retention, embedding re-training/evaluation harness, per-employee knowledge permissioning beyond the vehicle default (probably Phase 10/16) → **post-MVP / future**.

**Boundary rule:** Phase 6 never acquires knowledge autonomously, never executes externally, and never imports Phase 7/14 tables or Phase 5 changes.

---

## 28. Open Decisions (resolved in PLAN REVIEW)

All O-P6 decisions below are **resolved** (no longer open). Each is grounded in the Master Prompt (`MAHA_Master_Prompt_OpenCode`: §13 knowledge pipeline; three canonical tables `knowledge_sources`/`knowledge_documents`/`knowledge_chunks`; PostgreSQL + pgvector; Redis + Celery; provider abstraction) and shows **no conflict** with `00_MASTER_SPEC`, `PHASE_3`, `PHASE_4`, `PHASE_5`, or `DECISIONS.md`. Rows flagged **guardrail** are decided now but carry an implementation-time trigger.

| ID | Decision | Resolution (final) |
|---|---|---|
| O-P6-SCOPE | Recommended subset (sources/documents/chunks + crawl/upload + retrieval + context seam) vs wider ingestion now. | **DECIDED: subset** (matches DB-04/§10 + Master §25 gating). Collections/versions/jobs-tables/OCR excluded (§27). |
| O-P6-STORE | Raw-file storage: object storage vs PG blobs. | **DECIDED: `StorageService` abstraction** — raw binaries go to local filesystem (dev) or S3/R2-compatible object store (prod, existing `object_store_*` settings), **never PG `bytea`**. Parsed text (chunk/retrieval source) stays in PG `TEXT`, bounded (size caps §9). Alignment: DB-15, Install §10–§11, Tech Stack §12, Master production services line (object storage). *Guardrail:* wire `object_store_*` env during implementation. |
| O-P6-MODEL | Embedding model + provider. | **DECIDED: OpenAI `text-embedding-3-small` (1536d, cosine)** via the existing model registry; swap is config-only (providers behind the OpenAI provider abstraction per Master). *Guardrail:* `OPENAI_API_KEY` must be present in prod (FakeAdapter covers dev/test). |
| O-P6-DIMS | Dimension lock policy. | **DECIDED: dims + model locked per document** (`embed_model`/`embed_dimensions`, §7.4); retrieval refuses column/model mismatch (§12, `ERR_EMBEDDING_MODEL_MISMATCH`). |
| O-P6-CHUNK | Chunk size/overlap defaults. | **DECIDED: size 800 / overlap 120 tokens**; configurable per document + per source (spec suggests ranges, so defaults are implementation detail). |
| O-P6-INDEX | HNSW vs IVFFlat. | **DECIDED: HNSW cosine** (`vector_cosine_ops`), PG-only DDL with dialect-scoped no-op on SQLite (Phase 3 precedent).
| O-P6-PRECISION | `vector` (fp32) vs `halfvec`. | **DECIDED: `vector(1536)` fp32** (correctness first); reconsider at scale (TR-16). |
| O-P6-BIGINT | PK type for high-volume table. | **DECIDED: INT everywhere now** (phases 1–5 consistency). *Guardrail:* `knowledge_chunks` gets BIGINT if production rows approach ~1M before Phase 9 (single additive migration). |
| O-P6-CRAWL | Default crawl bounds. | **DECIDED: 25 pages / depth 2 / 1 request per 2s**, configurable per source (`crawl_config` JSONB). |
| O-P6-JOBS | Dedicated `ingestion_jobs` table vs row lifecycle. | **DECIDED: row lifecycle + Celery identity** (mirrors shipped `plans.generation_status`); revisit only if Phase 20 observability demands history. |
| O-P6-VERSIONS | `document_versions` table vs column + SUPERSEDED. | **DECIDED: `version` column + SUPERSEDED chunks**; table only if audit/rollback makes it necessary. |
| O-P6-RETRIEVE-AUTH | Retrieval endpoint role. | **DECIDED: VIEWER+ reads** (LOW-risk read per MCP §4/§5); mutations MANAGER+. |
| O-P6-CONTEXT-PERM | Per-employee/source knowledge permissioning in MVP. | **DECIDED: org-level now**; employee-scoped filters with Phase 10 permission profiles. |

**Review outcome:** no specification conflicts found; every recommended direction is spec-compliant. Only pre-implementation guardrails: `OPENAI_API_KEY` presence, `object_store_*` env wiring, and the BIGINT scale trigger.

---

## 29. Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| P6-R1 | Cross-tenant retrieval via vector search (the feared category) | Medium | Critical | Hard org `WHERE` before similarity + composite FKs + dedicated isolation tests (B-rows-closer fixture) + no unbounded vector surface (§8/§19/§24). |
| P6-R2 | Prompt injection via uploaded docs / crawled sites | High | Medium/High | Data-only context placement (SEC-08), adversarial fixtures, HEAD is never generated above context layer (§15). |
| P6-R3 | Embedding cost runaway / denial-of-wallet | Medium | High | Metered `embed()` + limits preflight + `max_chunks_per_doc` + size caps (SEC-11). |
| P6-R4 | Embedding model/dimension drift silently mixing | Low | Medium | Dims+model locked per document; retrieval refuses mismatch (§12). |
| P6-R5 | Stale `PROCESSING` from crashed workers | Medium | Medium | Lease + beat reconcile sweep; idempotent CAS claims (§16/§20). |
| P6-R6 | pgvector/HNSW DDL breaking SQLite test suite | High(env) | Medium | Dialect-scoped DDL (Phase 3 precedent); vector column variant; PG-only tests in CI (§13/§25). |
| P6-R7 | Retrieval relevance disappointment (TR-09) | Medium | Medium | Chunk config + evaluation on seed data + min_score + citation UX; iterate in Phase 10. |
| P6-R8 | Scope bleed into chat/memory/research | High (process) | Medium | Hard boundary rules (§4/§27); no conversations/memory/agent tables; no autonomous acquisition. |
| P6-R9 | Parser fragility (non-compliant PDFs/XLSX) | Medium | Low/Medium | Typed per-format errors, empty-content rejection, worker retry, clean FAILED path (§10/§21). |

---

## 30. Implementation Sequence (proposed order for the implementation phase)

1. **Models + migration:** `app/models/knowledge.py`, `constants.py` additions, `app/models/__init__.py`, `b60000000001_knowledge_engine`; PG CI wiring (HNSW DDL, vector variant).
2. **Embedding operation:** registry entry + `OpenAIAdapter.embed()`/`FakeAdapter.embed()`, gateway `embed()` middleware (limits → metered usage), audit/errors.
3. **Parsing + cleaning + chunking services** (pure, unit-tested).
4. **Ingestion services + repositories:** `IngestionService` (upload path), `CrawlService` (robots/rate-limit), document lifecycle + audit.
5. **Workers:** `knowledge_tasks.py` (`ingest`/`crawl`/`reconcile`), celery_app include + beat, leases.
6. **Retrieval + context:** `RetrievalService` + `RetrievedContext` + `ContextBuilder` knowledge section + runtime seam + data-sent capture.
7. **API router** (§17) + RBAC + schemas; register in `app/main.py`.
8. **Frontend `/knowledge` UX** (§18) + design-system components.
9. **Full test suite + security/isolation/idempotency passes** (§24), then run `./scripts/check-backend.sh` + `./scripts/check-frontend.sh`.
10. **Verify + commit checkpoint** (no Phase 7 start; Phase 5 untouched).

*This document is a plan — nothing here has been committed. The O-P6 decisions were resolved in the PLAN REVIEW (§28); implementation has not started and Phase 5 remains untouched.*