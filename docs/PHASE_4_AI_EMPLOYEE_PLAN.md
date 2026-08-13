# PHASE 4 — AI Employee Foundation (AI Gateway + Runtime Boundaries)

**Plan only — no implementation yet. Phase 3 (`848c730`, tag `phase-3-database-business`) is NOT modified.**

**Sources read:** `MAHA_Master_Prompt_OpenCode.pdf`, `docs/00_MASTER_SPEC.md`, `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md` (Phase 4 + Phase 5), `docs/DECISIONS.md` (D-01…D-09, D-AUTH, D-AUTONOMY, D-BUDGET, D-LIMITS, D-WHATSAPP), Backend Schema §1–§22, Implementation Plan §1–§24, Tech Stack §1–§19, MCP/Security §1–§25, Sub-Agent Architecture §1–§30, App Flow §1–§19, Settings/Database/Deployment §1–§31, Installation §1–§27, PRD §1–§16, Content Guidelines §1–§21, UI/UX Design System §1–§30, and the live Phase 1–3 code (`app/models/*`, `app/modules/auth|organizations|business|employees|goals|audit/*`, `app/db/base_repository.py`, `config/settings.py`, migration chain `b20000000001…b20000000006`).

---

## 1. Intent & Scope framing

The canonical checklist Phase 4 ("AI Gateway", D-01) requires the provider-agnostic AI layer with usage/cost tracking (AI-01…AI-07, ANA-05, TR-02). This plan widens Phase 4 to **AI Employee Foundation**: the configuration/definition surface of the AI employee plus the AI Gateway plus the **explicit runtime boundaries** (MODEL → CONTEXT → POLICY → APPROVAL → EXECUTION) that every later phase builds on.

It deliberately does **not** implement the engines — no orchestrator, no sub-agents, no tool execution, no MCP, no memory, no RAG, no task/approval engines. Those stay in their owning phases; this phase builds the *configuration data*, the *provider abstraction*, the *prompt/context architecture*, and the *boundary contracts* those engines will honor.

### 1.1 Reconciliation with the canonical checklist

| Checklist item | Req IDs | Where it lands in this plan |
|---|---|---|
| Provider abstraction (OpenAI, Anthropic, Gemini) | AI-01 | §4.9 Provider abstraction; §5.6 AI Gateway design |
| Operations `generate()`, `embed()`, `classify()`, `extract()`, `plan()` | AI-02 | §5.6 — `plan()` is a stub contract only (engine deferred) |
| Request metadata (model, tokens, latency, tool calls, cost) | AI-03 | §4.15 Token/cost controls; §5.3 `usage_records` |
| Budget/limit enforcement (tokens, retries, timeouts, org/employee budgets) | AI-04, SEC-11 | §4.15; §5.7 (hard-stop in gateway, not post-hoc) |
| Minimum-context + data-sent tracking | AI-05, SEC-15 | §4.14 Context assembly; §5.9 |
| Provider SDKs only where required | AI-06 | §5.6; pyproject additions |
| Secrets backend-only; never in prompts/context | AI-07, SEC-17 | §4.29 Secrets management; §5.9 |
| Usage recorded to usage_records/task_runs | ANA-05, TR-02 | §5.3 (`usage_records` pulled forward per O-P3-USAGE) |
| No chain-of-thought exposure | UIUX-07, Master §20 | §4.6, §4.27 |
| Maya first config (emp_type MARKETING, L2 default) | EMP-03, EMP-05, D-AUTONOMY | §4.1–§4.6 (config surface) |
| Employee context builder | EMP-07 | §4.14 (assembles business profile + goals + config; memory/knowledge deferred) |
| Natural-language goal → plan | EMP-06 | Deferred (Phase 5 Planner). Phase 4 defines the goal→context contract only. |
| Policy/permission/approval boundaries | EMP-02, AGENT-07, AGENT-12, D-09 | §4.18–§4.20 (contracts + read surface; engine deferred to Phase 9) |

The guiding rule, repeated throughout: **configuration is not execution authority.** A row in `employee_tools`/`employee_permissions` or an `autonomy_level` value only describes what *could* happen; nothing executes in Phase 4.

---

## 2. Existing foundation to build on (Phase 1–3)

- `ai_employees` (Backend Schema §7; EMP-03): `name`, `employee_type` (`MARKETING`), `status` (`DRAFT/ACTIVE/PAUSED/DISABLED/ARCHIVED`), `autonomy_level` (default `2`, CHECK 1–3, D-AUTONOMY), `is_primary`, `system_instructions`, `personality` (JSONB), `working_hours` (JSONB), `configuration` (JSONB). Composite unique `(organization_id, id)` + partial unique primary per org.
- `employee_skills`, `employee_tools` (with `risk_level` CHECK LOW/MEDIUM/HIGH/CRITICAL, TOOL-04), `employee_permissions` (with `permission_type` CHECK AUTO/APPROVAL/MANUAL/DENIED, EMP-02). These ARE the seed of the Policy/Tool registries.
- `goals` (anchor of the core loop; org-scoped, optional employee binding).
- `TenantRepository` + `get_tenant_or_404` (TR-01) — org injected from context, never client.
- `get_org_context` (404 for non-members, D-AUTH), `require_role`, `ViewerScoped` read / `ManagerScoped` write ladder.
- `record_audit` append-only + `audit/events.py` event vocabulary.
- `config/settings.py` already has `openai_api_key`, `anthropic_api_key`, `google_api_key` placeholders (server-side only).
- pyproject: **no AI SDKs installed yet** (AI-06 "add packages only when needed").
- pgvector infra enabled (no knowledge tables yet — Phase 6).

---

## 3. Core principle: Configuration vs Execution Authority

The single most important design rule of this phase. Every subsystem below is built around it.

```
 MODEL ─▶ CONTEXT ─▶ POLICY ─▶ APPROVAL ─▶ EXECUTION
   │          │          │          │            │
 LLM decides context is  backend    human        tool/MCP
 proposes   assembled   decides    decides      layer runs
 actions    (min-data)  allowed/    (HIGH/        only after
 (no        from        denied/    CRITICAL;      POLICY says
 authority) business    requires   never the      ALLOWED and
            data        approval   model itself)  APPROVED
```

1. **MODEL** — the LLM proposes (text, structured intents, tool-call drafts). It holds **zero authority**: it cannot authorize, approve, or execute.
2. **CONTEXT** — the backend assembles only the minimum necessary business context (AI-05): business profile snapshot, goal context, employee config. Knowledge/memory join later phases. Retrieved content is untrusted data (SEC-08).
3. **POLICY** — the backend decides, from DB rows only, what is allowed, what is denied, and what requires approval (EMP-02). Configured-but-not-enabled, risk-gated, or DENIED actions are rejected before any execution path exists.
4. **APPROVAL** — high/medium risk (per autonomy level) pauses for an authenticated human decision. The model can never self-approve (D-09). (Engine ships Phase 9; Phase 4 defines the boundary and data requirements.)
5. **EXECUTION** — the tool/integration layer runs only after POLICY = ALLOWED and APPROVAL = GRANTED. In Phase 4 there is no execution layer at all; the boundary is defined and tested as a contract.

**Invariant:** no code path in Phase 4 (and no future engine) may reach execution unless it passes through the POLICY gate. Tests enforce this.

---

## 4. AI Employee definitions — the 35 items

### A. Identity, lifecycle & configuration

#### 4.1 Identity (item 1)
`ai_employees` is the identity row: `name` (unique per org), `employee_type` (`MARKETING` for Maya, D-04), `is_primary` (exactly one primary per org). Phase 4 adds no columns; it defines **reading** identity through a canonical schema (`AIEmployeeIdentityRead`) and stable references (`organization_id`, `employee_id`) used by every AI record in later phases.

#### 4.2 Role (item 2)
- **Employee role** = the business function the employee performs (`MARKETING` now). Drives default skill sets and Maya's first configuration (EMP-05).
- **Sub-agent roles** (Orchestrator/Planner, Research, Strategy, Content, Campaign, Lead/CRM, Analytics/Optimization) are **internal implementation details** (D-04), explicitly deferred to Phase 5/10. Phase 4 only reserves the concept in the employee `configuration` schema so it can be expressed later without migration.
- **User roles** interacting with the employee remain the D-AUTH ladder (OWNER…VIEWER); AI employee configuration edits require MANAGER+.

#### 4.3 Status (item 3)
Statuses already exist and are DB-checked: `DRAFT`, `ACTIVE`, `PAUSED`, `DISABLED`, `ARCHIVED`. Phase 4 defines **semantics** for the AI runtime:
- `DRAFT` — configuration in progress; no AI calls allowed (gateway refuses).
- `ACTIVE` — AI calls permitted, subject to policy/limits.
- `PAUSED` — AI calls blocked (operator pause), no execution.
- `DISABLED` — blocked; requires admin action.
- `ARCHIVED` — immutable historical view; all AI calls refused.
The gateway must consult employee status before any provider call (server-authoritative; UI only displays).

#### 4.4 Lifecycle (item 4)
`DRAFT → ACTIVE ⇄ PAUSED → DISABLED/ARCHIVED` with audit events on every transition (`ai_employee.status_changed` already in vocabulary). Phase 4 adds gateway-side enforcement: status is checked in the gateway `preconditions()` gate, not just at the API boundary, so **no** later caller can bypass it.

#### 4.5 Config (item 5)
The `configuration` JSONB is the **runtime knob surface** (engine/limits/model overrides). Phase 4 defines its canonical schema (Pydantic, validated on write):
```jsonc
{
  "model": { "provider": "openai", "model": "gpt-4o-mini", "temperature": 0.7, "max_tokens": 2048 },
  "limits": { "max_tool_calls_per_run": 30, "max_retries": 2, "timeout_seconds": 60,
              "max_tokens_per_run": 10000, "daily_budget_usd": 5.0 },
  "skills": ["research", "strategy", "content", "campaign", "lead_crm", "analytics"],
  "agents": []   // reserved for Phase 5 sub-agent wiring; no execution in Phase 4
}
```
Config is **data only** — it declares capability and limits; it never grants execution. Writes are MANAGER+ and audited.

#### 4.6 Personality & tone (item 6)
`personality` JSONB defines brand voice (Content §3, SET-03): `{tone, personality, words_to_use[], words_to_avoid[], visual_style}`. This feeds prompt assembly (system layer) but is **strictly presentation** — it must never override policy or carry authority. UI never exposes chain-of-thought (UIUX-07, Master §20); personality is visible as the employee's voice, not its reasoning.

### B. Context & goals

#### 4.7 Business context (item 7)
`business_profiles` is "the employee's business brain" (Backend Schema §6). Phase 4 defines the **BusinessContext** assembler that projects a bounded, token-counted snapshot: name, industry, description, USP, target audience, products/services, brand voice, competitors. Assembled fresh per request (no stale cache), stored nowhere except `usage_records.data_sent_summary` for audit (AI-05). Business data remains org-scoped through `TenantRepository`.

#### 4.8 Goals integration (item 8)
`goals` (Phase 3) is the anchor of the core loop (Master §4). Phase 4 defines the **goal context projection** used by the gateway and context builder: `title`, `objective_type`, `target_value/current_value/unit`, `priority`, `status`, `deadline`, `employee_id` (if bound). This is a **read-only projection for context**; goal-to-task planning (EMP-06) is deferred to Phase 5 Planner. The contract: any future planner receives goals through this same typed projection.

### C. AI Gateway & providers

#### 4.9 Provider abstraction (item 9)
A single internal `AIGateway` with pluggable `ProviderAdapter`s (AI-01). No application code touches provider SDKs directly (Install §5). Adapters: `OpenAIAdapter`, `AnthropicAdapter`, `GoogleAdapter`, plus `FakeAdapter` for deterministic tests. Provider selection is **backend-decided** (from employee config → org default → settings default); the model can never pick a provider.

#### 4.10 Model config (item 10)
Per-employee model settings live in `ai_employees.configuration.model` (overrides) with org/system defaults in settings. Every model entry is validated against a **model registry** (code-level catalog: provider, model id, capabilities, cost-per-1k tokens, context window). Unknown/unavailable models are rejected at config-write time, not at call time.

#### 4.11 AI Gateway (item 11)
`app/modules/ai/gateway.py` exposes typed operations (AI-02):
- `generate(prompt, system, context, config) → GenerationResult`
- `embed(text, config) → EmbeddingResult` (interface + wiring; real usage ships with Knowledge Engine Phase 6)
- `classify(text, labels, config) → ClassificationResult`
- `extract(text, schema, config) → ExtractionResult`
- `plan(goal, context, config) → PlanResult` — **contract stub**: returns a schema placeholder / raises `NotImplementedInPhase4` until Phase 5. Keeps the call surface stable so the engine drops in without reshaping the gateway.
Every operation flows through the same middleware chain: preconditions (employee exists/active) → limits check → context binding → provider call → metadata capture → usage record → audit (for security-relevant operations).

#### 4.12 Prompt architecture (item 12)
Layered, compiled at request time (never stored as one blob):
1. **Platform layer** (backend-authored, immutable): system identity, authority boundaries ("you may propose but never authorize/approve/execute"), tool-call contract, output-format rules.
2. **Employee layer** (from `system_instructions` + `personality`): role, voice, tone, working hours (SET-03).
3. **Context layer** (assembled, §4.14): business profile snapshot, goal projection, any explicit user-supplied data.
4. **Turn layer**: the user's current message + conversation history (conversations table ships Phase 7; Phase 4 supports single-turn + caller-supplied history).
Untrusted content (docs/websites/etc.) never appears above the context layer and never carries instructions (SEC-08) — enforced by construction and by tests.

#### 4.13 System instruction management (item 13)
`system_instructions` is user-editable (MANAGER+) but bounded: a `max_system_instructions_chars` limit prevents prompt-hijacking via instruction bloat. System instructions are injected only into the **employee layer**; platform-layer authority text is appended **after** user instructions so it can't be overridden. Versioning of instructions is deferred (Phase 16 Settings); Phase 4 stores current + updated_at and audits changes.

#### 4.14 Context assembly (item 14)
`ContextBuilder` implements AI-05 (minimum necessary context):
- Projects business profile + goals into typed, bounded structures (token-budgeted).
- Trims to `context_budget_tokens` (from config/limits), oldest/least-relevant dropped first.
- Records a **data-sent summary** per call in `usage_records.data_sent_summary` (what data, which model, why) for the retention/privacy audit trail (MCP Sec §19).
- Never includes secrets, credentials, or other tenants' data (SEC-17, SEC-09).

#### 4.15 Token/cost controls (item 15)
- Every call is metered into `usage_records`: provider, model, operation, input/output/total tokens, latency_ms, tool_calls, estimated_cost_usd, status, error_code (AI-03).
- **Hard limits enforced in the gateway, before and during the call** (SEC-11, D-BUDGET): per-request `max_tokens`, per-run `max_tokens_per_run`, `max_retries`, `timeout_seconds`, org daily budget, employee daily budget (D-LIMITS defaults; configurable).
- Budget exceeded → request refused with `BudgetExceededError` and audit entry; **no partial execution, no post-hoc billing surprise** (TR-02 denial-of-wallet).
- Cost estimation uses the model registry's per-1k-token rates; final numbers are recorded from provider usage when available.

#### 4.16 Retry/timeout (item 16)
- Defaults (D-LIMITS): `max_retries=2`, `timeout_seconds=60`, exponential backoff with jitter, bounded.
- Retry only on **transient** failures (429/5xx/timeout); never on 4xx validation, policy denials, or budget stops.
- Retry amplification is bounded (max total attempts, total tokens, and cost per request) so a flapping provider cannot exceed the budget (SEC-11, TR-07).
- Timeouts are per-provider (some providers have longer ceilings); configured in the model registry.

#### 4.17 Streaming (item 17)
The gateway exposes a streaming variant of `generate()` returning an async iterator of deltas. **No SSE endpoint ships in Phase 4** — SSE is Phase 7 AI Chat (D-05; Tech Stack §13). Phase 4 only establishes the streaming interface so Phase 7 plugs in without gateway changes. Streaming carries the same limits/metering/audit chain (tokens aggregated at completion).

### D. Boundaries

#### 4.18 Execution boundaries (item 18)
Defined as an enforceable contract, engine not built:
- No tool call, action, publish, send, or mutation may occur through the AI Gateway in Phase 4.
- `employee_tools` entries describe *possible* tools (allowlist + risk), `employee_permissions` describe *gates*; neither creates an execution path.
- The future execution path must implement `PolicyDecision` (ALLOW / DENY / REQUIRE_APPROVAL) computed from DB rows — LLM output is never the source of this decision (EMP-02, MCP Sec §25).
- Phase 4 ships a **read surface** for effective policy (§5.8, endpoint `GET /employees/{id}/effective-policy`) so the config-vs-execution distinction is visible and testable.

#### 4.19 Autonomy levels (item 19)
Per App Flow §15 / D-AUTONOMY:
- **L1 Assistant** — suggests; nothing auto-executes (all meaningful actions require human trigger).
- **L2 Approval (default)** — low-risk actions auto; medium/high-risk require approval.
- **L3 Autonomous** — approved categories run without repeated approval, but HIGH/CRITICAL still require approval; hard security policies always apply.
Phase 4 maps `autonomy_level` to the approval boundary definition (§4.20) and enforces it in the policy computation stub. The autonomy control UI is Phase 16 (SET-10); the default stays L2.

#### 4.20 Approval boundaries (item 20)
Derived purely from backend rows: `employee_tools.risk_level` × `employee_permissions.permission_type` × `autonomy_level`:
- LOW risk + AUTO permission → auto (within limits).
- MEDIUM + AUTO + L3 → auto; otherwise → approval.
- HIGH/CRITICAL → **always approval**, regardless of autonomy (D-08, D-09, PRD §7, Master §9).
- DENIED permission → denied outright.
- AI never self-approves (D-09); approval is independent of model output. The Approval Engine (state machine, Approve/Edit/Reject/expiry) ships Phase 9; Phase 4 defines the `ApprovalRequirement` computation and its data contract (`actions`/`approvals` tables land Phase 9).

### E. Interaction architecture

#### 4.21 Conversation architecture (item 21)
`conversations`/`messages` tables are Phase 7 (chat). Phase 4 defines the **contract**: conversation is org+employee-scoped; message types USER/ASSISTANT/TOOL/SYSTEM; per-message token metadata; history trimming to context budget; never stores chain-of-thought. The gateway accepts caller-supplied history now so Phase 7 becomes a table-backed call, not a gateway change.

#### 4.22 Command interface (item 22)
Define a typed **command schema** for the future chat/command palette (UI/UX §24 Ctrl+K): verbs like `Do #1`, `Review Campaign`, `Analyze Competitor` (FLOW-10). Phase 4 ships the schema (Pydantic) and a validation router stub; the executable command engine is Phase 7+.

### F. Reliability & observability

#### 4.23 Error handling (item 23)
Typed error taxonomy surfaced through the API and UI (UIUX-18 safe error IDs): `AIProviderError`, `AITimeoutError`, `AIRateLimitError`, `AIBudgetExceededError`, `AIPolicyDeniedError`, `AIApprovalRequiredError`, `AIValidationError`, `AIStatusBlockedError`. Each maps to a stable code + human message; no stack traces, no secrets, no raw provider payloads in responses.

#### 4.24 Auditability (item 24)
Extend `audit/events.py` with AI events: `ai.generate`, `ai.embed`, `ai.classify`, `ai.extract`, `ai.policy_denied`, `ai.budget_stopped`, `ai.config.updated`, `ai.status_changed`. `record_audit` captures org, actor, resource, outcome, and details (never payloads/secrets, MCP Sec §20). Every gateway call that is denied/blocked/limited is audited.

#### 4.25 Observability (item 25)
Structured logs carry `organization_id`, `employee_id`, `operation`, `provider`, `model`, `correlation_id` (Master §24). AI metrics exported: calls, tokens, latency, estimated cost, tool calls, error rate, budget stops (ANA-07 skeleton). No usage/chain-of-thought in logs.

#### 4.26 Usage tracking (item 26)
`usage_records` is the canonical meter (ANA-05, TR-02, Backend Schema §18). Pulled forward from Phase 18 per O-P3-USAGE recommendation. Every provider call writes a row (success or failure-with-code). This powers Phase 14 analytics and Phase 18 billing without schema change.

### G. Security & tenancy

#### 4.27 Security boundaries (item 27)
- No secrets in prompts, context, memory, logs, or tool output (AI-07, SEC-17, MCP Sec §13).
- No chain-of-thought exposure (Master §20; UIUX-07).
- Untrusted data treated as data (SEC-08) from the prompt architecture up.
- No execution path exists in Phase 4, eliminating whole classes of risk (tool poisoning, approval bypass) by construction.
- Provider keys via secret management / env only (SEC-03); never client-configurable.

#### 4.28 Tenant isolation (item 28)
Every AI call is bound to a resolved `OrgContext` (D-AUTH). `usage_records` carries `organization_id` (composite FK with employee like other employee children), reads/writes via `TenantRepository`. Cross-tenant calls are structurally impossible (TR-01) and tested.

#### 4.29 Secrets management (item 29)
Provider keys already exist as `settings.*` placeholders; Phase 4 reads them server-side only, supports env/secret-manager (DEP-13), never echoes them, and adds a startup validation (fail-fast in production if a configured provider lacks a key — mirroring `validate_production_settings`). A provider is only "available" if its key resolves.

### H. Delivery items

#### 4.30 API design (item 30)
New routers under `/api/v1` (org id from path, resolved by `get_org_context`):
- `GET /organizations/{org_id}/ai/usage` — usage_records (MANAGER+; org-scoped).
- `GET /organizations/{org_id}/employees/{id}/effective-policy` — resolved policy view (VIEWER+ read).
- `PATCH /organizations/{org_id}/employees/{id}/configuration` — runtime config/model/limits (MANAGER+; audited). (Extends existing employee router or its own module.)
- `POST /organizations/{org_id}/ai/echo` (dev only) — returns validated gateway config for a model registry check; **no real provider calls exposed in Phase 4 public API**.
- `GET /organizations/{org_id}/ai/models` — read-only model registry (VIEWER+).
All responses org-scoped; writes RBAC-gated; all audited.

#### 4.31 DB changes (item 31)
One additive table: `usage_records` (BIGINT PK per O-P3-BIGINT; org FK CASCADE; `employee_id` FK composite with org, nullable; `provider`, `model`, `operation`, `input_tokens`, `output_tokens`, `total_tokens`, `latency_ms`, `tool_calls`, `estimated_cost_usd NUMERIC(14,6)`, `status`, `error_code`, `data_sent_summary JSONB`, `correlation_id`, timestamps). No new columns on existing tables — `ai_employees.configuration` JSONB absorbs model/limits. See §5.3 for the full DDL plan.

#### 4.32 Frontend changes (item 32)
None required for Phase 4 (backend foundation, matching Phase 3 precedent). Optional read-only surfaces (usage, effective-policy, config view) are noted as Phase 16 Settings UI scope. Phase 4 does not ship chat/streaming UI (Phase 7).

#### 4.33 Test strategy (item 33)
Unit: gateway ops with `FakeAdapter`; limits/budget enforcement; retry/backoff; context assembly token budgeting; cost estimation. API: RBAC matrix, tenant isolation, status-blocked, DENIED policy. Migration: fresh PG upgrade + downgrade round-trip. Security: no-secret-in-prompt, no-secret-in-log, budget hard-stop, policy-can-never-be-overridden-by-model tests. See §5.9.

#### 4.34 Migration strategy (item 34)
Additive, backward-compatible migration (`b40000000001_usage_records`), CI runs `alembic upgrade head` on PG then `current` = head, downgrade round-trip tested. No data backfill, no column mutation on existing tables (DB-08). See §5.10.

#### 4.35 In-scope vs deferred scope (item 35)
**IN:** provider abstraction + gateway ops (generate/embed/classify/extract + plan stub), model registry, context builder, prompt/instruction architecture, limits/budget hard-stop, usage_records, effective-policy read surface, config validation + status enforcement, typed errors, audit/observability, tenant isolation, secrets wiring, tests.
**DEFERRED (later phases):** orchestrator/planner/sub-agents (5/10), tool execution + MCP gateway (5/18), knowledge/RAG (6), chat + SSE + conversations/messages tables (7), task engine (8), approval engine + actions/approvals tables (9), memory (14), analytics dashboards (14), billing (18), settings UI incl. autonomy control (16), frontend AI workspace (7).

---

## 5. Closing report (14 items)

### 5.1 Architecture (item 1)
```
Frontend (later phases)
   │  HTTPS
   ▼
FastAPI modular monolith
   ├─ auth / organizations / business / employees / goals (existing)
   ├─ AI module (NEW)
   │     gateway.py  (operation entry: preconditions → limits → context → provider → usage)
   │     providers/  (openai | anthropic | google | fake adapters)
   │     registry.py (model catalog, per-1k cost, context window)
   │     context.py  (BusinessContext + GoalContext projections, token-budgeted)
   │     prompts.py  (platform | employee | context | turn layers)
   │     limits.py   (budget/limit engine, hard-stop)
   │     usage.py    (usage_records writer)
   │     policy.py   (PolicyDecision computation — no execution)
   │     errors.py / schemas.py / router.py
   ├─ audit (existing record_audit, extended vocabulary)
   └─ config (settings: provider keys, limits defaults, model registry)
           │
           ▼
   PostgreSQL (usage_records) + provider APIs (OpenAI/Anthropic/Gemini)
   (Redis/Celery: workers not used in Phase 4 — no async jobs yet)
```

### 5.2 Runtime flow (item 2)
1. Request arrives → `get_org_context` (404 non-member) → role gate.
2. Gateway preconditions: employee exists in org, status ACTIVE.
3. Limits engine: check org daily budget, employee daily budget, per-request limits → budget stop if exceeded (audit).
4. ContextBuilder assembles business profile + goal projection, trimmed to budget (data-sent summary captured).
5. Prompt compiled (platform → employee → context → turn).
6. Provider adapter called with model from config/registry; timeout + retry policy applied.
7. Response + usage metadata → `usage_records` row; audit only for denied/blocked events.
8. Policy surface is query-only in Phase 4; nothing proceeds toward EXECUTION.

### 5.3 DB changes (item 3)
`usage_records` (BIGINT id; org FK CASCADE; employee_id nullable composite-FK `(organization_id, employee_id) → ai_employees`; provider/model/operation varchar; input/output/total_tokens int; latency_ms int; tool_calls int default 0; estimated_cost_usd NUMERIC(14,6); status varchar CHECK (ok/failed/blocked/denied/budget); error_code varchar null; data_sent_summary JSONB null; correlation_id varchar; created_at/updated_at). Indexes: `(organization_id, created_at)`, `(organization_id, employee_id, created_at)`. Unique constraint pattern follows existing employee-child composite-FK convention.

### 5.4 Backend modules (item 4)
New `app/modules/ai/` package (gateway, providers, registry, context, prompts, limits, usage, policy, schemas, router, errors) + `app/models/usage.py` (UsageRecord) + registration in `app/models/__init__.py` + migration `b40000000001_usage_records` + router wired in `app/main.py` + settings additions (per-provider key presence validation, limit defaults, model registry). pyproject adds provider SDKs (openai; anthropic and google-genai only if enabled — AI-06).

### 5.5 Frontend changes (item 5)
None in Phase 4 (backend foundation only). Read-only AI surfaces deferred to Phase 16 Settings; chat/streaming UI to Phase 7.

### 5.6 AI Gateway design (item 6)
- `AIGateway` (sync core; streaming iterator for generate; async-ready).
- `ProviderAdapter` protocol: `generate()`, `embed()`, `classify()`, `extract()`, `stream_generate()`, plus metadata (`provider_name`, supported ops).
- `ModelRegistry` (code catalog): id → {provider, capabilities, cost_per_1k, context_window, timeout_ms}.
- `UsageRecorder`: writes usage_records atomically with the operation's session.
- `LimitsEngine`: pure function of (config, usage aggregates, request) → Allow/Refuse reason.
- `PolicyComputer`: maps tools × permissions × autonomy → `PolicyDecision` (no execution).
- `plan()` raises a defined `NotImplementedInPhase4` until Phase 5.

### 5.7 Security boundaries (item 7)
Secrets server-side only; min-context; untrusted-data-as-data; no execution path; policy cannot be overridden by model output; tenant isolation structural; audit on every blocked/denied/limited event; fail-fast provider-key validation in production; typed errors with no internals leaked.

### 5.8 API endpoints (item 8)
As §4.30: usage read, effective-policy read, config patch, model registry read, dev echo. All org-scoped, RBAC-gated, audited. No public LLM-facing call endpoints in Phase 4 (the gateway is internal; chat comes in Phase 7).

### 5.9 Test strategy (item 9)
- **Unit (FakeAdapter):** each operation; limits (token, budget, retry, timeout); context trimming; cost estimation; policy matrix (risk × permission × autonomy); error mapping.
- **API:** RBAC matrix; tenant isolation (org A can't read/write org B usage/config); employee status blocking; config validation; DENIED permission; budget stop.
- **Migration:** fresh PG `upgrade head` + `current`; downgrade round-trip; constraint/index smoke.
- **Security:** no secrets in prompts/context/logs (assert on FakeAdapter captures); no chain-of-thought in any response; policy override attempts rejected; budget hard-stop (TR-02).
- **CI:** ruff, mypy, PG migrations + tests, SQLite tests, security scans (existing pipeline, extended).

### 5.10 Migration sequence (item 10)
`b40000000001_usage_records` only — additive, create-only, backward-compatible, `down_revision = "b20000000006"`. Followed by CI `alembic upgrade head` + `current` + downgrade check. No existing-table changes.

### 5.11 MVP scope (item 11)
The 35 items above, exactly; AI Gateway works across at least one real provider + FakeAdapter for tests; usage/cost tracked to usage_records; limits hard-enforced; policy read surface shipped; config validated; no engines.

### 5.12 Deferred scope (item 12)
All execution, orchestration, sub-agents, tool/MCP execution, knowledge/RAG, memory, chat/SSE/conversations tables, task engine, approval engine + actions/approvals tables, analytics dashboards, billing, settings/autonomy UI, frontend AI workspace. Each explicitly listed in §4.35 with its owning phase.

### 5.13 Risks (item 13)
| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| P4-R1 | Provider call leaks secrets/context to model | Low | Critical | min-context, no-secret injection, data-sent audit, tests |
| P4-R2 | Cost runaway despite limits | Medium | High | gateway hard-stop before/during call, budgets (D-LIMITS), alerts |
| P4-R3 | Scope creep into execution/orchestration | High (process) | Medium | explicit IN/DEFERRED list (§4.35), phase gate, no execution path |
| P4-R4 | Chain-of-thought exposure via API errors/logs | Low | High | typed errors, no raw provider payloads, no CoT in responses |
| P4-R5 | Provider SDK churn / model registry drift | Medium | Low | SDKs only when enabled (AI-06), registry pinned + tests |
| P4-R6 | SQLite vs PG usage_records divergence | Medium | Low | same JSONB variant pattern, migration tested on PG in CI |
| P4-R7 | Policy read surface implies execution (config≠authority confusion) | Medium | Medium | explicit docs + tests asserting nothing executes from policy |

### 5.14 Open decisions (item 14)
- **O-P4-SCOPE:** confirm the widened "AI Employee Foundation" (Gateway + config surface + boundaries) vs strictly canonical AI Gateway.
- **O-P4-PROVIDERS:** which provider(s) ship for MVP — OpenAI only first (recommended), with Anthropic/Gemini adapters behind the same interface (AI-01 satisfied), or all three from day one.
- **O-P4-BUDGET:** confirm D-LIMITS default numbers (30 tool-call cap, 2 retries, 60s timeout, 10k tokens/run, daily budget) as configurable defaults.
- **O-P4-USAGE:** confirm pulling `usage_records` forward from Phase 18 (recommended, resolves O-P3-USAGE).
- **O-P4-PLAN-STUB:** confirm `plan()` ships as a schema-stub raising `NotImplementedInPhase4` (recommended) vs omitted until Phase 5.
- **O-P4-MODEL-REGISTRY:** confirm code-level model catalog (recommended) vs a DB table (overkill now).
- **O-P4-AUTH-RULE:** confirm config edits MANAGER+, usage reads MANAGER+ (recommended; consistent with Phase 3).

Prospective entries for `docs/DECISIONS.md` once confirmed: **D-P4-FOUNDATION**, **D-P4-PROVIDERS**, **D-P4-BUDGET**, **D-P4-USAGE**.

---

## 6. Exit gate for Phase 4

- `alembic upgrade head` clean on fresh PostgreSQL (CI) + `alembic current` = `b40000000001`; downgrade round-trip passes.
- AI Gateway executes `generate()` (and stubs the rest) against at least one real provider and FakeAdapter in tests; usage recorded to `usage_records` with tokens/latency/cost/status.
- Limits engine hard-stops budget/token/retry/timeout violations; audit entries written for blocked/denied/limited events.
- Effective-policy endpoint returns backend-derived decisions; no code path can execute anything (no tools, no MCP, no publish).
- Tenant-isolation + RBAC + security test suites green; no secrets/chain-of-thought in prompts, logs, or responses (asserted by tests).
- Backend ruff/mypy + PG/SQLite pytest + security scans green in CI; frontend unaffected.
- No Phase 5 work started; Phase 3 untouched.

*This document is a plan — nothing here has been committed. Awaiting confirmation of the open decisions, especially O-P4-SCOPE and O-P4-PROVIDERS.*
