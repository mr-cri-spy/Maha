# DECISIONS — MAHA (Mashnu AI Employee)

**Purpose:** Decision log for architectural, scope, and specification-conflict resolutions. Per Master Prompt §2 and §28, major deviations from the specs are recorded here. Status values: **DECIDED** (made & committed), **PROPOSED** (recommended, awaiting confirmation), **OPEN** (unanswered by specs — needs an owner).

---

## A. Automatic Decisions (derived from spec precedence, no conflict)

| ID | Decision | Rationale | Source |
|----|----------|-----------|--------|
| D-01 | **Consolidated canonical phase list.** Use the 22-phase canonical sequence in `PROJECT_IMPLEMENTATION_CHECKLIST.md` (Phase 0 Foundation … Phase 21 Workforce Expansion). It reorders the Master Prompt 23-phase and Implementation Plan 17-phase lists into one sequence that satisfies the Master Prompt's explicit phases while following the Implementation Plan's "recommended development order" (auth → business → employee → knowledge → gateway → engine → chat → tasks → approvals → marketing → content → social → leads → analytics → memory → hardening → settings → WhatsApp → billing → deployment → testing → beta). | Resolves phase-ordering conflict C-01 by using the checkpoint/gate discipline both specs demand (per §25, §29). | Master §26; Impl Plan §3–21, §22 |
| D-02 | **Canonical content lifecycle states:** DRAFT → REVIEW → APPROVAL → SCHEDULED → PUBLISHED → ANALYZED, with "Ready for Approval" as a UI-derived state. | Resolves C-05; Master Prompt is the precedence source. | Master §15; Content §14 |
| D-03 | **MVP navigation:** App Flow sidebar (Home, AI Employee, Tasks, Marketing, Leads, Analytics, Integrations, Settings) with **Approvals promoted to top-level** (core trust surface). Post-MVP upgrade to the flat UI/UX nav list. | Resolves C-04; keeps MVPr minimal but does not hide approvals. | App Flow §16; UI/UX §5 |
| D-04 | **Marketing Employee (Maya) is a configuration of the AI Employee Engine**, not a separate codebase; the 7 sub-agents (Orchestrator/Planner, Research, Strategy, Content, Campaign, Lead/CRM, Analytics/Optimization) are internal implementation details. | Core architectural principle repeated in 4 docs. | Master §5, §18; Tech Stack §18; Backend Schema §22; Sub-Agent §29 |
| D-05 | **SSE (not WebSockets) for AI streaming in V1.** | Explicit spec; simpler, sufficient. | Tech Stack §13 |
| D-06 | **pgvector, no separate vector DB; modular monolith, no Kubernetes/microservices; custom orchestration, no LangGraph yet; no external MCP servers in MVP.** | Explicit MVP constraints in multiple docs. | Tech Stack §1,§4,§6; Install §6; MCP Sec §23 |
| D-07 | **Razorpay primary payments; Stripe later; billing isolated from AI execution.** Prices stored as INR (₹). | PRD pricing + Tech Stack. | PRD §11; Tech Stack §14 |
| D-08 | **Publishing agent is the only path to external publish, and it requires approval + policy + account ownership validation.** | Sub-Agent §11; MCP Sec §5. | Sub-Agent §11; MCP Sec §5 |
| D-09 | **AI can never approve its own high-risk action.** Approval state machine is server-authoritative and independent of model output. | Master §9, MCP Sec §15. | Master §9; MCP Sec §15 |

## A2. Confirmed Decisions (user-confirmed during Phase 2 planning)

| ID | Decision | Status |
|----|----------|--------|
| D-AUTH | **Authentication & authorization split.** Supabase Auth handles identity & sessions (signup/login/reset/OAuth, MFA-ready); MAHA FastAPI owns ALL authorization: org membership, RBAC, tenant isolation, business authorization, AI employee/tool/approval permissions. Never trust `organization_id`, `role`, or permissions from the frontend — always derive server-side from DB. Resolves C-02. Supersedes the earlier "self-built JWT vs external provider" question. | DECIDED |
| D-BUDGET | **"Budget" = AI execution budget**, tracked org → employee → task → agent → tool, incl. tokens, cost, execution/task/tool-call/retry limits, and timeouts. Marketing/ad spend is a separate future system (not part of MVP budget tracking). Supersedes the earlier "■5k MVP budget interpretation" question (G-15) — remaining build/burn framing stays open as a commercial concern, not a Phase 2 scope blocker. | DECIDED |
| D-NAV | **Primary navigation:** Home, Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics, Knowledge, Integrations, Settings. Supersedes the earlier "MAHA branding" question (G-17) — branding copy is deferred; navigation structure is what Phase 2 ships. | DECIDED |

## B. Proposed Decisions (recommended — need your confirmation)
| D-WHATSAPP | **WhatsApp timing.** | Design the WhatsApp webhook + integration-account framework in the integration layer (Phase 12), **ship the full AI WhatsApp loop post-MVP (Phase 17)** after Meta approval + validation. | Ship in MVP; post-MVP (rec). | Resolves C-03; aligns PRD list vs Impl Plan ordering. | Before Phase 12 |
| D-INT | **MVP integrations set.** | MVP = Website crawl + Meta (IG/FB) publishing + transactional email. Defer WhatsApp loop, Gmail, Google Business Profile, LinkedIn/X/YouTube, Ads, HubSpot/Salesforce behind the unified SocialProvider + integration accounts. | Full PRD set in MVP; minimal set (rec). | Resolves C-06; controls Meta approval/effort. | Before Phase 12 |
| D-EMAIL | **Email provider.** | **Resend** (simple, generous free tier) for verification, notifications, approval alerts, reports. | Resend (rec); SendGrid; SES. | Non-blocking; needed by notifications/settings. | Before Phase 5 |
| D-RESEARCH | **Web research/search provider.** | Use a controlled search API (e.g., SerpAPI/Brave Search) + Playwright crawl with robots.txt/rate limits, both behind the research tool (never raw to LLM). | SerpAPI; Brave; Tavily; internal search. | Research Agent (Phase 10). G-03. | Before Phase 10 |
| D-IMAGE | **Image/creative generation provider.** | Defer to post-MVP; when built, use a provider abstraction (e.g., OpenAI images / Replicate / provider of choice) behind Creative Tool; never expose provider keys to models. | OpenAI images; Replicate; Stability; defer (rec). | Creative Agent; content assets. G-04. | Post-MVP |
| D-AUTONOMY | **Default autonomy level at onboarding.** | Default Maya to **Level 2 (Approval)** on first setup; allow upgrade to L3 (semi/autonomous) later; hard security policies always apply. | L1; L2 (rec); L3. | Onboarding + safety posture. G-14. | Before Phase 2 |
| D-LIMITS | **Initial rate/cost limit defaults.** | Define concrete starter defaults: e.g., max 30 tool calls/workflow, 2 retries, cost ceiling per workflow + daily org budget; publish in settings. | Concrete defaults (rec); config-only. | Cost denial-of-wallet protection. G-06. | Before Phase 9 |

## C. Open Items (unanswered by specs — owner needed)

| ID | Open item | Notes | Needed by |
|----|-----------|-------|-----------|
| O-01 | Approval expiration duration/default | Specs mention "expiration" but no value/semantics. | Phase 9 |
| O-02 | OAuth token refresh strategy per provider | Refresh window, scope re-consent UX per (Meta/WhatsApp/Gmail). | Phase 12 |
| O-03 | Backup schedule, retention window, PITR specifics | Spec requires automated backups + restore testing only. | Phase 19 |
| O-04 | Data retention / deletion / privacy policy (GDPR / India DPDP) | Affects memory retention + marketing emails + beta. | Phase 19/20 |
| O-05 | In-app notification delivery mechanism | Email only? In-app inbox? Both? | Phase 16 |
| O-06 | Plan entitlement matrix (exact per-plan limits) | Limits per plan: tasks, AI budget, employees, integrations, storage. | Phase 18 |
| O-07 | Test framework specifics | pytest assumed backend; frontend runner unstated (Vitest / Playwright component). Pick per stack. | Phase 0 |
| O-08 | Admin panel (admin.mashnu.com) scope | Referenced; no requirements defined. Non-blocking. | Future |
| O-09 | Multi-region / data residency | Non-blocking for MVP. | Future |

## D. Architecture & Scope Commitments (recorded per Master §2)

- **Repository split:** `frontend/`, `backend/`, `workers/`, `infrastructure/`, `docs/`, `scripts/`, `tests/`, `docker/`. Worker code kept inside the backend package (celery app) sharing models/services — modular monolith, one deployable AI engine. (Master §7; Install §2)
- **Backend module map:** auth, organizations, business, employees, knowledge, goals, tasks, agents, tools, approvals, marketing, content, leads, CRM, analytics, integrations, billing, audit, AI, workers, config. (Backend Schema §21)
- **Tenant rule:** every tenant-owned entity carries `organization_id`; all queries go through an org-scoped base repository. Non-negotiable. (Settings §14; Master §8)
- **No** microservices, Kubernetes, separate vector DB, external MCP, autonomous ad-spend, multiple employees, enterprise SSO, or custom models in MVP. (Impl Plan §22)
- **Observability** traces every important execution with organization_id, employee_id, task_id, agent_run_id. (Master §24)
- **Content engine must never fabricate** prices, discounts, testimonials, certifications, stats, awards, guarantees, medical/financial/legal claims. (Content §16)

## E. Decision Log (append chronologically)

| Date | ID | Decision | Status | Owner |
|------|----|----------|--------|-------|
| 2026-08-12 | D-01…D-09 | Spec-derived decisions documented above | DECIDED | — |
| 2026-08-12 | D-AUTH | Supabase Auth for identity; FastAPI owns authorization/RBAC/tenant isolation | DECIDED | Product/Eng owner |
| 2026-08-12 | D-BUDGET | Budget = AI execution budget (tokens/cost/limits), not marketing spend | DECIDED | Product/Eng owner |
| 2026-08-12 | D-NAV | Primary nav: Home, Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics, Knowledge, Integrations, Settings | DECIDED | Product/Eng owner |
| 2026-08-12 | D-WHATSAPP, D-INT, D-EMAIL, D-RESEARCH, D-IMAGE, D-AUTONOMY, D-LIMITS | Proposed decisions awaiting confirmation | PROPOSED | Product/Eng owner |
| 2026-08-12 | O-01…O-09 | Open items awaiting owner | OPEN | Product/Eng owner |
| 2026-08-13 | D-ORG-BUDGET | **Two-tier AI budget (Claude review decision 1).** Org-wide aggregate ceiling (`organizations.ai_daily_budget_usd`, default 25.0) is the HARD upper bound across ALL employees; per-employee ceiling remains in validated `configuration.daily_budget_usd`. Admission = atomic conditional UPDATE against the ledger row (`SET spent WHERE committed+spent+cost <= ceiling`) so concurrent requests cannot race past the ceiling (no check-then-act). Spend truth = `usage_records` SUM (canonical meter); ledgers hold only the in-flight reservation, released after each op. No billing in this phase. | DECIDED | Product/Eng owner |
| 2026-08-13 | D-USAGE-STATUS | **Usage status semantics (Claude review decision 2).** `ok` = provider call completed; `failed` = reached provider but failed; `budget` = operation actually STOPPED by a budget enforcement point mid-flight — Phase 4 has no such path, so it is reserved and never emitted. Pre-flight budget denial writes NO usage record and is audited `ai.budget_stopped`. A successful provider response is NEVER relabeled `budget` because cumulative daily usage crossed a threshold. | DECIDED | Product/Eng owner |
| 2026-08-13 | D-READ-ONLY-GEN | **Read-only generation policy (Claude review decision 3).** ACTIVE employee + valid config + within budget + valid context + policy allows generation ⇒ AI generation is permitted **without requiring any tool grant**. HIGH/CRITICAL tool visibility remains DENIED (tool execution does not exist in Phase 4). This grants NO external execution authority — the MODEL → CONTEXT → POLICY → APPROVAL → EXECUTION invariant stands, and Phase 4 runtime never reaches execution. Semantics for side-effecting actions are revisited when Phase 5 adds execution capabilities. | DECIDED | Product/Eng owner |

---

*When a PROPOSED decision is confirmed or an OPEN item is resolved, move it to the log with status DECIDED and date. Any deviation from `00_MASTER_SPEC.md` must be recorded here.*