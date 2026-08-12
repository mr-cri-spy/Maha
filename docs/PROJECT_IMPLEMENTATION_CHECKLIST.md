# PROJECT IMPLEMENTATION CHECKLIST — MAHA (Mashnu AI Employee)

**Purpose:** Canonical phase-by-phase implementation checklist consolidating the Master Prompt 23-phase list (Master §26) and the Implementation Plan 17-phase list (Impl Plan §3–21). Every phase has: objective, requirement IDs (from `00_MASTER_SPEC.md`), deliverables, security gates, tests, and an exit gate. Phase 1 must not be implemented until instructed.

**Legend:** M = MVP, P = post-MVP, F = future. Phase numbering below is the canonical sequence used by this project (reconciles both source phase lists; see DECISIONS.md D-01).

---

## Phase 0 — Foundation (Scaffold & Environment)

**Objective:** Stand up the repository, toolchain, infrastructure skeleton, and CI so every later phase builds on a tested base. Reconciles Impl Plan "Phase 0" and Master "Phase 1".

**Req IDs:** BE-01, BE-02, BE-06, BE-07, BE-08, DEP-01, DEP-03, DEP-05, DEP-06, DEP-10, DEP-11, DEP-12, TST-07, FE-01, FE-07, SEC-04, SEC-06.

**Deliverables:**
- [ ] `maha/` repository structure: `docs/`, `frontend/`, `backend/`, `workers/`, `infrastructure/`, `scripts/`, `tests/`, `docker/`, `.env.example`, `docker-compose.yml`, `README.md` (Master §7; Install §2)
- [ ] Git init + `.gitignore` (never commit `.env`/secrets) (Settings §4)
- [ ] Frontend scaffold: Next.js + TypeScript + Tailwind + shadcn/ui (FE-01)
- [ ] Backend scaffold: FastAPI + Pydantic + SQLAlchemy + Alembic project layout with `backend/config/{settings,database,security,logging}.py` (BE-06)
- [ ] Docker Compose for dev: frontend, backend, postgres, redis, worker (DEP-06; Install §21)
- [ ] Health + readiness endpoints (BE-07)
- [ ] Structured logging + Sentry skeleton (BE-08; ANA-06)
- [ ] CI (GitHub Actions): lint → type check → unit tests → frontend build → security scan (DEP-02, DEP-11, TST-07)
- [ ] `.env.example` with all env var names (DATABASE_URL, REDIS_URL, AI keys, Supabase, storage, email, Sentry DSN) — never real secrets (Install §19)

**Security gates:** No secrets in repo; dependency + secret scanning wired in CI; secure default headers on API.
**Tests:** CI green; `pytest` smoke; frontend builds.
**Exit gate:** `docker compose up` runs all services locally; `/health` and `/ready` respond; CI passes.

---

## Phase 1 — Authentication & Organizations

**Objective:** Registration, login, secure sessions, workspace (organization), and role-based membership. Reconciles Master "Phase 2" and Impl Plan "Phase 0 (auth part)".

**Req IDs:** PROD-02, DB-03, DB-09, SEC-01, SEC-02, SEC-03, SEC-04, BE-04, C-02/D-AUTH.

**Deliverables:**
- [ ] Auth decision implemented (Supabase Auth recommended; see DECISIONS D-AUTH)
- [ ] `users`, `organizations`, `organization_members` tables + migrations (DB-04)
- [ ] Roles: OWNER, ADMIN, MANAGER, MEMBER, VIEWER with backend-enforced RBAC (DB-09; Master §17)
- [ ] JWT/session handling; secure cookies; logout; password reset (via provider or self-hosted)
- [ ] Workspace creation + membership invite (basic)
- [ ] `organization_id` enforced on all tenant-scoped queries from day one (DB-03, SEC-09)
- [ ] MFA-ready design (provider-native MFA hook) — enable later (SEC-02)
- [ ] Auth endpoints: `/auth/*`, `/organizations/*`, `/members/*`

**Security gates:** Tenant-isolation unit tests; no cross-org access; no secrets in logs; rate limiting on auth endpoints.
**Tests:** Auth flows (register/login/reset/logout), role matrix, cross-tenant denial, session invalidation.
**Exit gate:** A user can register, create an organization, add members with roles, and re-login; isolation tests pass.

---

## Phase 2 — Business Onboarding

**Objective:** Business profile + AI employee creation. Reconciles Master "Phase 3" and Impl Plan "Phase 1".

**Req IDs:** PROD-03, PROD-07, FLOW-01, FLOW-02, FLOW-03, DB-04, SET-02, SET-03, UIUX-07, UIUX-16.

**Deliverables:**
- [ ] `business_profiles` table + API (name, industry, description, website, location, target audience, products/services, USP, brand story, brand voice, competitors, goals, hours, contact) (DB-04; Backend Schema §6)
- [ ] `ai_employees` table + creation (identity, type, status, autonomy level, system instructions, personality, config) (Backend Schema §7)
- [ ] Onboarding flow: collect business info → connect integrations (Skip allowed) → create Maya (FLOW-02, FLOW-03)
- [ ] "Meet your AI employee" screen with View Plan / Start Working (FLOW-03)
- [ ] Employee setup sequence states (truthful progress) (UIUX-16)

**Security gates:** Onboarding data is tenant-scoped; input validation (Pydantic); no sensitive data in HTML.
**Tests:** Onboarding journey; business profile CRUD; role limits (Viewer cannot edit business).
**Exit gate:** A business can complete onboarding and create its AI employee.

---

## Phase 3 — Database Foundation (Full Schema)

**Objective:** Complete the canonical schema + Alembic migrations + indexes + tenant enforcement patterns. Reconciles Master "Phase 4" and the Impl Plan "recommended order" (DB before engine).

**Req IDs:** DB-01…DB-15, BE-05.

**Deliverables:**
- [ ] All core tables (DB-04): users, organizations, organization_members, business_profiles, ai_employees, employee_skills, employee_tools, employee_permissions, goals, tasks, task_steps, task_runs, conversations, messages, knowledge_sources, knowledge_documents, knowledge_chunks, integrations, integration_accounts, campaigns, content_items, content_assets, leads, lead_activities, crm_stages, approvals, actions, action_results, analytics_events, campaign_metrics, ai_memories, ai_decisions, notifications, subscriptions, usage_records, audit_logs
- [ ] Agent tables (DB-05): agents, agent_skills, agent_tools, agent_runs, agent_messages, agent_tasks, agent_memory, agent_permissions, agent_outputs, agent_errors
- [ ] pgvector extension + embeddings-ready columns (DB-02)
- [ ] Indexes per Settings §15 (org_id, employee_id, user_id, status, timestamps, external/campaign/lead/task IDs, composite org_id+status) (DB-06)
- [ ] FK/unique/check constraints (DB-07)
- [ ] Alembic baseline + backward-compatible migration discipline (DB-08)
- [ ] Encrypted credentials column design for integration_accounts (DB-11, SEC-03)
- [ ] Base repository/session pattern enforcing organization_id on every query (TR-01)

**Security gates:** Encryption at rest for credentials; tenant-scoped query pattern in place before business logic.
**Tests:** Schema tests; constraints; index smoke; migration up/down on fresh + seeded DB.
**Exit gate:** Alembic applies cleanly; model maps to schema; isolation helper tested.

---

## Phase 4 — AI Gateway

**Objective:** Provider-agnostic AI layer with usage/cost tracking. Reconciles Master "Phase 7" and Install "AI Dependencies".

**Req IDs:** AI-01…AI-07, ANA-05, TR-02.

**Deliverables:**
- [ ] Provider abstraction: OpenAI, Anthropic, Google Gemini via unified interface (AI-01)
- [ ] Operations: `generate()`, `embed()`, `classify()`, `extract()`, `plan()` (AI-02)
- [ ] Request metadata: model, input/output tokens, latency, tool calls, estimated cost (AI-03)
- [ ] Budget/limit enforcement: tokens, retries, timeouts, org/employee budgets (AI-04, SEC-11)
- [ ] Minimum-context principle + data-sent tracking (AI-05, SEC-15)
- [ ] Secrets backend-side only; never in prompts/context (AI-07, SEC-17)
- [ ] Provider keys via secret management/.env (SEC-03)

**Security gates:** No provider key exposure; cost ceiling hard-stop; retry amplification bounded.
**Tests:** Per-provider generate/embed; failure/timeout handling; cost recording; limit enforcement.
**Exit gate:** A single internal call surface works across providers; usage recorded to usage_records/task_runs.

---

## Phase 5 — AI Employee Engine

**Objective:** Reusable core: Orchestrator → Planner → Agent Registry → Tool Registry → Policy Engine → Approval Engine → Execution Engine → Analytics → Memory. Reconciles Master "Phase 5" and Impl Plan "Phase 3".

**Req IDs:** EMP-01…EMP-09, AGENT-01, AGENT-03, AGENT-04, AGENT-05, AGENT-06, AGENT-09, AGENT-10, TOOL-02, TOOL-03, TOOL-04.

**Deliverables:**
- [ ] Orchestrator (supervisor) — routes work, validates, handles failure (AGENT-01)
- [ ] Planner — natural-language goal → structured plan/tasks (EMP-06)
- [ ] Agent Registry + Tool Registry (EMP-01)
- [ ] Policy Engine — backend decides skills/tools/data/approval; LLM never authorizes (EMP-02)
- [ ] Approval Engine interface (full engine in Phase 9)
- [ ] Execution Engine with validation pipeline (schema → policy → authorization → execute) (AGENT-09, TOOL-06)
- [ ] Supervisor limits: max agents, tool calls, runtime, retries, cost (AGENT-10)
- [ ] Structured agent-to-agent messages (AGENT-04)
- [ ] Persisted agent/task state (AGENT-05)
- [ ] Maya marketing configuration as first employee profile (EMP-05)

**Security gates:** Per-agent permission profiles; tool allowlist enforcement; no free-form NL agent loops (SEC-13, AGENT-07).
**Tests:** Orchestrator planning; policy enforcement; limit enforcement; failure escalation; structured messaging.
**Exit gate:** A natural-language goal produces a validated, observable plan that respects policy.

---

## Phase 6 — Knowledge Engine

**Objective:** Business knowledge pipeline with semantic retrieval. Reconciles Master "Phase 6" and Impl Plan "Phase 2".

**Req IDs:** PROD-07, FLOW-13, DB-02, TOOL-11, TR-09, SEC-08.

**Deliverables:**
- [ ] Website crawling (Playwright/HTTPX/BeautifulSoup) behind explicit tool w/ robots.txt + rate limits (TOOL-11)
- [ ] Document upload + extraction: PDF (pypdf), Word (python-docx), spreadsheets (openpyxl), text (Install §10)
- [ ] Clean → chunk → embed → store in pgvector (DB-02; Master §13)
- [ ] `knowledge_sources`, `knowledge_documents`, `knowledge_chunks` tables (DB-04)
- [ ] Semantic retrieval API (retrieve → context → AI)
- [ ] Treat retrieved content as untrusted data (SEC-08)

**Security gates:** Malicious document/website handling; file type + size + upload security; no prompt-override via content.
**Tests:** Crawl happy path; chunking; embedding round-trip; retrieval relevance; malicious-content safety.
**Exit gate:** Maya can answer from business knowledge; retrieval quality acceptable; injections neutralized.

---

## Phase 7 — AI Employee Chat

**Objective:** Conversation UI + SSE streaming + tool calling + task creation. Reconciles Master "Phase 10" and Impl Plan "Phase 4".

**Req IDs:** FLOW-10, FE-05, UIUX-07, UIUX-08, DB-04 (conversations/messages), TR-12.

**Deliverables:**
- [ ] Conversation + message tables; USER/ASSISTANT/TOOL/SYSTEM messages + token metadata (DB-04; Backend Schema §11)
- [ ] SSE streaming endpoint (FE-05)
- [ ] Chat UI in AI Employee Workspace (UIUX-07)
- [ ] Live activity feed with truthful operational progress (UIUX-08)
- [ ] Tool calling from chat via policy gate; task creation from chat (App Flow §12)
- [ ] Global chat access with action buttons (Do #1 / Review Campaign / Analyze Competitor) (FLOW-10)

**Security gates:** Chat never exposes chain-of-thought; tool calls validated by policy; session/org binding (SEC-09).
**Tests:** Streaming; tool-call validation; prompt injection in chat; tenant isolation.
**Exit gate:** User chats with Maya; Maya streams responses and can create tasks via approved tools.

---

## Phase 8 — Task Management

**Objective:** Full task lifecycle. Reconciles Master "Phase 9" and Impl Plan "Phase 5".

**Req IDs:** PROD-03, FLOW-04, DB-10, BE-10, TR-08.

**Deliverables:**
- [ ] `goals`, `tasks`, `task_steps`, `task_runs` tables + APIs (DB-04)
- [ ] Task states: Planned, Pending, Running, Waiting Approval, Executing, Completed, Failed, Cancelled (Impl Plan §8)
- [ ] Priority, dependencies, scheduling, retries, history, logs (Impl Plan §8)
- [ ] task_runs record model/tokens/latency/status/cost (DB-10)
- [ ] Idempotency + retries with backoff; timeout enforcement (BE-10)
- [ ] Task creation from goals and from chat

**Security gates:** Task execution respects policy; no unbounded retries; run cost recorded.
**Tests:** Task state machine; retries; duplicate/at-least-once; failure recovery.
**Exit gate:** Goals reliably produce scheduled, observable, resumable tasks.

---

## Phase 9 — Human Approval Engine

**Objective:** Risk-aware approvals. Reconciles Master "Phase 11" and Impl Plan "Phase 6".

**Req IDs:** PROD-04, FLOW-05, UIUX-10, AGENT-12, SEC-10, SEC-11, TOOL-04, TOOL-05.

**Deliverables:**
- [ ] `approvals`, `actions`, `action_results` tables (DB-04)
- [ ] Risk classification applied to tools/actions (LOW/MEDIUM/HIGH/CRITICAL) (TOOL-04)
- [ ] Auto-run for LOW; approval required for HIGH/CRITICAL; MEDIUM configurable (TOOL-04; MCP Sec §4)
- [ ] Approve / Edit / Reject / expiration (Impl Plan §9; G-07 for duration)
- [ ] Approval UX: what/why/expected outcome/risk/affected accounts (UIUX-10)
- [ ] Approval state machine backend-enforced; AI cannot self-approve (SEC-10)
- [ ] Approval Center UI (FLOW-05)

**Security gates:** Server-authoritative transitions; no model-driven approval; audit each decision (SEC-08/SEC-13).
**Tests:** Approval matrix per risk level; reject/expire; race conditions; bypass attempts; audit entries.
**Exit gate:** High-risk actions pause for authenticated human decision; no bypass path.

---

## Phase 10 — Marketing Agents (Maya skills)

**Objective:** First employee skill set: research, strategy, content, campaign, lead/CRM, analytics/optimization sub-agents. Reconciles Master "Phase 12" and Impl Plan "Phase 7".

**Req IDs:** PROD-08, AGENT-02, AGENT-07, AGENT-08, AGENT-11, AGENT-14, AGENT-15, TOOL-11, G-03.

**Deliverables:**
- [ ] Seven sub-agents wired into orchestrator: Orchestrator/Planner, Research, Strategy, Content, Campaign, Lead/CRM, Analytics/Optimization (AGENT-02)
- [ ] Per-agent permission profiles + tool restrictions (AGENT-07)
- [ ] Parallel execution for independent work only (AGENT-11)
- [ ] Research agent (web + knowledge search) behind controlled tools (TOOL-11; G-03 research provider decision)
- [ ] Strategy agent (audience segmentation, channels, pillars, KPIs)
- [ ] Content agent (posts, captions, blogs, emails, scripts, CTAs per platform rules) (Content §7)
- [ ] Campaign agent (structure, objectives, audiences, schedules, budget recommendations)
- [ ] Lead/CRM agent (qualification, scoring, classification, follow-ups)
- [ ] Analytics/Optimization agent (metrics → insights → recommendations)
- [ ] Creative agent concept (image/video prompts; not publishing) (AGENT-14)
- [ ] Publishing agent gated to approved content only (AGENT-15)

**Security gates:** Publishing agent cannot act without approval; research cannot mutate; CRM cannot message.
**Tests:** Each agent workflow; permission boundaries; supervisor limits; observability.
**Exit gate:** Maya can execute a full marketing goal end-to-end with approvals enforced.

---

## Phase 11 — Content Engine

**Objective:** Pillars, brand voice, calendar, generation, lifecycle. Reconciles Master "Phase 13" and Impl Plan "Phase 8".

**Req IDs:** PROD-07, FLOW-11, UIUX-11, SET-04, ANA-08, Content §4–§16.

**Deliverables:**
- [ ] Brand settings: voice, tone, pillars, words to use/avoid, visual style (SET-04; Content §3)
- [ ] Content pillar mixing to avoid repetitive ads (Content §4)
- [ ] Content generation flow: Goal → Audience → Platform → Pillar → Type → Voice → Context → Generate → QC → Approval → Publish → Analyze (Content §6)
- [ ] Platform-specific rules (IG vs LinkedIn vs X vs WhatsApp) (Content §7)
- [ ] Quality checks: human-sounding, on-brand, accurate, CTA, platform fit, no unsupported claims (Content §8)
- [ ] Safety: never invent prices/discounts/testimonials/certifications/statistics/medical/financial/legal claims (Content §16)
- [ ] `content_items`, `content_assets` tables; lifecycle states (DB-04)
- [ ] Content calendar: daily/weekly/monthly proposals, user-editable (Content §15)
- [ ] Content Studio UX: calendar, grid/list, preview, platform previews, brand controls, scheduling (UIUX-11)

**Security gates:** Content validation before any publish; no unsupported claims; approve-before-schedule.
**Tests:** Lifecycle transitions; quality check failures regenerate; platform rules; safety claims.
**Exit gate:** Maya proposes on-brand, platform-aware content through the full lifecycle with approval.

---

## Phase 12 — Social Integrations (Meta)

**Objective:** Unified provider + Meta publishing + scheduling. Reconciles Master "Phase 14" and Impl Plan "Phase 9".

**Req IDs:** INT-02, INT-03, INT-10, TOOL-09, TOOL-10, G-08, TR-05, TR-06.

**Deliverables:**
- [ ] SocialProvider interface: publish(), schedule(), get_posts(), get_metrics(), get_comments(), get_account() (INT-02)
- [ ] Meta (Instagram + Facebook) connector via Graph API (INT-03)
- [ ] `integrations` + `integration_accounts` with encrypted credentials (INT-10; DB-11)
- [ ] OAuth flow + token refresh + reconnect UX (G-08, TR-05)
- [ ] Connection status/last sync in Integration settings (SET-06)
- [ ] Publishing gated by approval + policy (AGENT-15)
- [ ] Meta app review planning (TR-06)

**Security gates:** Tokens encrypted at rest; never exposed to models; publishing only via approved actions.
**Tests:** OAuth flow; publish/schedule; metrics pull; token expiry/refresh; provider failure handling.
**Exit gate:** Approved content can be scheduled and published to IG/FB; metrics retrieved.

---

## Phase 13 — Leads & CRM

**Objective:** Capture, qualify, score, pipeline, follow-ups. Reconciles Master "Phase 15" and Impl Plan "Phase 10".

**Req IDs:** PROD-08, FLOW-07, FLOW-08, UIUX-12, DB-04 (leads/crm).

**Deliverables:**
- [ ] Lead capture from website/WhatsApp/IG/FB/campaigns (FLOW-07)
- [ ] AI qualification + scoring + HOT/WARM/COLD classification (FLOW-07; Master §16)
- [ ] CRM pipeline: New → Contacted → Qualified → Proposal → Negotiation → Won/Lost (FLOW-08)
- [ ] AI lead summary, intent, score, recommended action (UIUX-12)
- [ ] `leads`, `lead_activities`, `crm_stages` tables (DB-04)
- [ ] Follow-up recommendations + tasks; AI updates stages from conversations (App Flow §10)
- [ ] Lead/CRM UX with Call/WhatsApp/Create Task actions (UIUX-12)

**Security gates:** CRM mutation permissions per agent; no cross-tenant lead access.
**Tests:** Lead ingestion; scoring; pipeline transitions; stage auto-updates; isolation.
**Exit gate:** Leads flow in, get qualified, enter CRM, and generate follow-up tasks.

---

## Phase 14 — Analytics & Memory

**Objective:** Business + operational analytics and AI memory/learning loop. Reconciles Master "Phase 16"/"Phase 17" and Impl Plan "Phase 12"/"Phase 13".

**Req IDs:** ANA-01…ANA-08, SET-07, AGENT-08, SEC-12.

**Deliverables:**
- [ ] analytics_events + campaign_metrics (daily aggregates) (DB-04; Backend Schema §16)
- [ ] Metrics: reach, engagement, clicks, leads, conversion, campaign performance, tasks, agent performance, AI cost, tool usage (ANA-01)
- [ ] Insights → recommendations → actions (DATA→INSIGHT→RECOMMENDATION→ACTION) (ANA-03, ANA-08)
- [ ] Memory layers: Global Business → Employee → Task → Agent Working (AGENT-08)
- [ ] Memory validation pipeline: candidate → validate → classify → tenant isolate → retention (SEC-12; MCP Sec §14)
- [ ] ai_memories + ai_decisions tables (audit-friendly, no hidden reasoning) (DB-12)
- [ ] Operational observability: org/employee/task/agent_run tracing (ANA-07)
- [ ] PostHog product analytics events (ANA-06)

**Security gates:** Memory tenant-isolated + retention enforced; no secrets in memory; decisions not chain-of-thought.
**Tests:** Metric aggregation; memory pipeline; retention; insights generation; poisoning resistance.
**Exit gate:** Business and AI operational metrics tracked; Maya learns and recommends next actions safely.

---

## Phase 15 — Security Hardening

**Objective:** Systemic security verification before production. Reconciles Master "Phase 19" and Impl Plan "Phase 14".

**Req IDs:** SEC-01…SEC-17, SR-01…SR-10, TST-05, TST-06.

**Deliverables:**
- [ ] Prompt-injection + indirect-injection defenses (SEC-07, SEC-08)
- [ ] Tool poisoning / MCP isolation posture (TOOL-08)
- [ ] Memory poisoning defense (SEC-12)
- [ ] Data exfiltration + privilege escalation controls (SR-05, SR-06)
- [ ] Rate limiting + cost ceilings hard enforcement (SEC-11)
- [ ] Audit log completeness review (DB-14, SEC-13)
- [ ] Secret scanning + dependency scanning + container scanning in CI (SEC-06)
- [ ] Secure uploads, CORS, headers (SEC-04)
- [ ] Backup + restore verification (SEC-05)
- [ ] Security test suite (TST-05, TST-06)

**Security gates:** All SEV/CRIT items closed; security tests green.
**Tests:** Full attack-surface suite (Master §23, MCP Sec §22).
**Exit gate:** Independent security review passes; no known critical vulns.

---

## Phase 16 — Settings & Notifications

**Objective:** Full settings + notifications. Reconciles Master "Phase 20" and Settings doc.

**Req IDs:** SET-01…SET-10, UIUX-14, G-13.

**Deliverables:**
- [ ] Settings sections: Business, AI Employee, Brand, Team, Integrations, Notifications, Security, Billing, Usage, Advanced (SET-01)
- [ ] Role-restricted actions (billing, team, integrations, approvals) (SET-05)
- [ ] Autonomy control UI (assistant → approval → semi/autonomous) (SET-10)
- [ ] Notifications: approval/lead/campaign/AI-report/billing/security alerts (SET-07)
- [ ] Notification delivery (email + in-app) (G-13)
- [ ] Plan-based limit config (SET-09)

**Security gates:** Settings mutations RBAC-gated.
**Tests:** Settings CRUD per role; notification triggers.
**Exit gate:** Full settings surface works with backend-enforced role permissions.

---

## Phase 17 — WhatsApp AI (post-MVP)

**Objective:** WhatsApp inbound/outbound AI loop. Reconciles Impl Plan "Phase 11" and PRD/App Flow integration lists (D-WHATSAPP).

**Req IDs:** FLOW-12, INT-04, TR-05, TR-06.

**Deliverables:**
- [ ] WhatsApp Business Cloud API (or Twilio) connector (INT-04)
- [ ] Webhook validation + security (Install §14)
- [ ] Inbound: Customer → WhatsApp → Webhook → FastAPI → AI Employee → Lead/CRM → Response (FLOW-12)
- [ ] Outbound follow-ups gated by approval + policy
- [ ] Credentials backend-only; encrypted at rest (INT-10)

**Security gates:** Webhook signature verification; approval for outbound messaging; token safety.
**Tests:** Webhook validation; inbound conversation; lead creation; outbound approval; injection safety.
**Exit gate:** WhatsApp lead conversations create/update CRM records with human-gated messaging.

---

## Phase 18 — Billing (post-MVP)

**Objective:** Subscription plans + usage credits. Reconciles Impl Plan "Phase 15" and PRD business model.

**Req IDs:** PROD-09 (revenue), INT-06, INT-12, DB-13, G-05.

**Deliverables:**
- [ ] `subscriptions`, `usage_records` full lifecycle (DB-04, DB-13)
- [ ] Plans: Starter ₹2,999 / Growth ₹7,999–9,999 / Pro ₹19,999+ (PRD §11)
- [ ] Usage credits for high-cost AI video generation + high-volume messaging (PRD §11)
- [ ] Razorpay integration (INT-06); billing isolated from AI execution (INT-12)
- [ ] Plan entitlement limits configurable (G-05)

**Security gates:** Billing RBAC; webhook signature verification; usage reconciliation.
**Tests:** Plan limits; usage metering; subscription lifecycle.
**Exit gate:** Paid plans enforce entitlements and track usage against budget.

---

## Phase 19 — Deployment & Monitoring

**Objective:** Production pipeline, backups, observability. Reconciles Master "Phase 21" and Settings/Deployment doc.

**Req IDs:** DEP-01…DEP-14, G-09, G-10.

**Deliverables:**
- [ ] Staging + production environments (DEP-01)
- [ ] Docker images: frontend, API, worker; versioned deployments (DEP-06)
- [ ] CI/CD: build → push → staging → migration → smoke → AI/integration tests → manual approval → prod (DEP-02)
- [ ] Cloudflare DNS/HTTPS; subdomains (DEP-04, DEP-07)
- [ ] Backups + PITR where supported + restore tested (DEP-08, SEC-05, G-09)
- [ ] Rollback capability; backward-compatible migrations (DEP-08)
- [ ] Monitoring: requests/errors/latency, DB, Redis, workers, AI tokens/cost, business metrics (DEP-12)
- [ ] Secrets via secret manager (DEP-13)
- [ ] Data retention policy (G-10)

**Security gates:** No secrets in images/env; container scans; restricted access.
**Tests:** Staging smoke; migration up/down; rollback drill; restore drill.
**Exit gate:** Production-like staging passes full quality gate (Master §31).

---

## Phase 20 — Full Testing & Beta Prep

**Objective:** Complete test coverage + beta launch with real businesses. Reconciles Master "Phase 22"/"Phase 23" and Impl Plan "Phase 16".

**Req IDs:** TST-01…TST-07, PROD-09 (MVP success criteria).

**Deliverables:**
- [ ] Full backend test suite (unit, API, DB, authz, tenant isolation) (TST-02)
- [ ] Frontend component/form/critical-flow tests (TST-03)
- [ ] AI prompt/tool/agent/workflow/failure/approval/security tests (TST-04)
- [ ] Security test suite complete (TST-05, TST-06)
- [ ] Beta with ~5 businesses (Impl Plan §19)
- [ ] Measure: usage, failures, human intervention, API cost, time saved, leads, satisfaction, retention (Impl Plan §19)
- [ ] Production quality gate checklist (Master §31)

**Tests:** Everything above green; beta metrics captured.
**Exit gate:** Quality gate passed; beta launched; metrics collected for iteration.

---

## Phase 21 — AI Workforce Expansion (future)

**Objective:** Additional employee types reusing the AI Employee Engine. Reconciles Master §5 (future), Impl Plan "Phase 17", PRD §12.

**Req IDs:** PROD-10, PROD-11, PROD-12 (future).

**Deliverables (future, not in current MVP scope):**
- [ ] Sales / Customer Support / HR / Finance / Operations employees as engine configurations
- [ ] Multi-employee workforce within one organization
- [ ] Advanced autonomous capabilities after validation

---

## Requirements → Phase Traceability (summary)

| Req category | Phases |
|--------------|--------|
| Product (PROD) | 1,2,4,5,7,10,11,13,14,18,21 |
| User flows (FLOW) | 2,5,6,7,8,9,10,11,13,17 |
| UI/UX (UIUX) | 2,5,7,9,11,13,16,20 |
| Frontend (FE) | 0,7,20 |
| Backend (BE) | 0,1,3,8,15 |
| Database (DB) | 1,3,5,6,8,9,11,12,13,14,18 |
| AI Gateway (AI) | 4 |
| AI Employee (EMP) | 5 |
| Sub-Agents (AGENT) | 5,10,14 |
| MCP/Tools (TOOL) | 5,6,9,12,15 |
| Security (SEC) | 1,3,4,5,6,9,14,15,19 |
| Settings (SET) | 2,11,16 |
| Integrations (INT) | 12,17,18 |
| Analytics (ANA) | 4,11,14,19 |
| Testing (TST) | 0,1,3,4,5,6,7,8,9,10,11,12,13,14,15,16,19,20 |
| Deployment (DEP) | 0,19,20 |

---

*Checklist is phase-gated: do not start a phase until its entry criteria and the prior phase's exit gate pass. Record deviations in DECISIONS.md.*
