# 00 — MAHA Master Specification

**Project:** MAHA — Mashnu AI Employee
**Company:** Mashnu AI
**Domain:** employee.mashnu.com
**Status:** Draft (pre-implementation)
**Source documents:** 12 official specifications (PRD, App Flow, Tech Stack, Content Guidelines, Backend Schema, Implementation Plan, Installation & Plugins, MCP & Security, Sub-Agent Architecture, Settings/Database/Deployment, UI/UX Design System, and the MAHA Master Prompt for OpenCode).

> This document is the single source-of-truth consolidation of the 12 specifications. It is the input for `PROJECT_IMPLEMENTATION_CHECKLIST.md` and `DECISIONS.md`. Requirement IDs below are referenced from the checklist and decision log.

---

## 1. Document Purpose

Consolidate all product, engineering, security, and operational requirements from the 12 source documents into one traceable requirements matrix. Identify conflicts, gaps, dependencies, risks, and MVP boundary. It does **not** invent new product requirements — every requirement below maps back to one or more source documents.

**Precedence order (per Master Prompt §2):**
1. Security requirements take priority.
2. Backend/database requirements control data architecture.
3. UI/UX controls product experience.
4. PRD controls product behavior.
5. Implementation Plan controls development order.

---

## 2. Product Identity

- **What it is:** An AI Employee Operating System — not a chatbot, CRM, content generator, social scheduler, or automation tool in isolation. It is a controlled business-execution platform combining AI Employees, Sub-Agents, Knowledge, Memory, Tasks, Tools, MCP, Approvals, Business Data, Integrations, Analytics, and Learning. (Master §3)
- **Core business loop:** Business Goal → Understand → Plan → Create Tasks → Select Sub-Agents/Tools → Execute → Validate → Human Approval (if required) → Action → Result → Analytics → Learning → Next Recommendation. (Master §4)
- **Positioning:** "Hire an AI employee that works for your business 24/7." Marketing Employee pitch: "Your AI marketing employee — plans, creates, executes, and optimizes your marketing." (PRD §15)
- **First employee:** Marketing AI Employee named **Maya**. Customers experience one employee; specialized sub-agents remain internal. (Master §5, Sub-Agent §29)
- **Target customer:** SMBs (real estate, restaurants, hotels, clinics, e-commerce, agencies, startups, professional services), 1–50 employees, need lead generation and online presence, limited marketing staff. (PRD §3)
- **Market:** Transition from AI assistants toward AI agents/employees; replace disconnected marketing tool stacks. (PRD §2)
- **Business model:** Subscription SaaS with usage credits. Starter ₹2,999/mo; Growth ₹7,999–9,999/mo; Pro ₹19,999+/mo. Separate usage credits for high-cost AI video generation and high-volume messaging. (PRD §11)
- **MVP validation target:** 5–10 real paying businesses using the Marketing Employee. (PRD §13, Impl Plan §19)
- **Long-term vision:** AI Workforce — Sales, Customer Support, HR, Finance, Operations employees on one reusable engine. (PRD §12, §16)

---

## 3. Core Execution Loop (Product-defining)

```
Business Goal
  → Understand (Business Knowledge + context)
  → Plan (structured plan, tasks, priorities, dependencies)
  → Create Tasks (task engine)
  → Select Sub-Agents/Tools (agent registry + tool registry)
  → Execute (execution engine)
  → Validate (schema, policy, quality checks)
  → Human Approval if required (approval engine)
  → Action (tool execution / external integration)
  → Result (action results)
  → Analytics (metrics + insights)
  → Learning (memory)
  → Recommend Next Action
  → Loop
```
(App Flow §18, Master §4, Backend Schema §1)

---

## 4. Requirements Matrix

Priority legend: **M** = MVP (must build), **P** = Post-MVP (Phase 1+ after MVP validation), **F** = Future/deferred.

### 4.1 Product

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| PROD-01 | Single AI Marketing Employee (Maya) experienced as one employee | Master §5; Sub-Agent §29 | M |
| PROD-02 | Business workspaces with multi-tenancy (User → Organization → Business) | Backend Schema §3 | M |
| PROD-03 | Goals → Plans → Tasks → Execution loop | PRD §10; Master §4 | M |
| PROD-04 | Human-in-the-loop; no unrestricted autonomy in V1 | PRD §7 | M |
| PROD-05 | Autonomy levels: L1 Assistant, L2 Approval, L3 Autonomous | App Flow §15; Backend Schema §7 | M |
| PROD-06 | Reusable AI Employee Engine (not separate codebases per role) | Tech Stack §18, §19; Backend Schema §22 | M |
| PROD-07 | Business Knowledge Base feeding all content and decisions | Content §2; PRD §4 | M |
| PROD-08 | Marketing capabilities: strategy, competitor research, content, campaigns, social publishing, leads, CRM, analytics, optimization | PRD §4 | M |
| PROD-09 | AI activity log and recommendations | PRD §14; App Flow §11 | M |
| PROD-10 | Reusable platform ready for future employees (Sales, Support, HR, Finance, Ops) | PRD §12; Sub-Agent §13 | P |
| PROD-11 | Multi-AI-employee workforce | PRD §12 | F |
| PROD-12 | Video generation, influencer features, autonomous advertising | PRD §14 | F |

### 4.2 User Flows

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| FLOW-01 | Landing/Login → Signup → Business Onboarding → Hire AI Employee → Setup → Knowledge → Analysis → Working | App Flow §1 | M |
| FLOW-02 | First-time onboarding: business name, industry, website, location, target customers, products/services, goals; connect website/IG/FB/WhatsApp/Gmail/GMB with Skip option | App Flow §2 | M |
| FLOW-03 | AI Employee creation sequence: understand business → analyze website → target audience → competitors → strategy → configure skills → first tasks → "Meet Maya" screen with View Plan / Start Working | App Flow §3 | M |
| FLOW-04 | Task engine flow: goal → plan → tasks → tools → approval → execute → monitor → optimize | App Flow §6 | M |
| FLOW-05 | Approval Center with Approve / Edit / Reject | App Flow §7; Impl Plan §9 | M |
| FLOW-06 | Marketing flow: Strategy, Campaigns, Content Calendar, Social Posts, Creative Studio, Competitors | App Flow §8 | M |
| FLOW-07 | Lead flow: collect → qualify → score → HOT/WARM/COLD → CRM → follow-up → conversion | App Flow §9; Master §16 | M |
| FLOW-08 | CRM pipeline: New → Contacted → Qualified → Proposal → Negotiation → Won/Lost | App Flow §10 | M |
| FLOW-09 | Analytics flow: DATA → INSIGHT → RECOMMENDATION → ACTION | App Flow §11; UI/UX §13 | M |
| FLOW-10 | Global AI chat with action buttons (Do #1, Review Campaign, Analyze Competitor) | App Flow §12 | M |
| FLOW-11 | Content lifecycle: DRAFT → REVIEW → APPROVAL → SCHEDULED → PUBLISHED → ANALYZED | Content §14; Master §15 | M |
| FLOW-12 | WhatsApp inbound: Customer → WhatsApp → Webhook → FastAPI → AI Employee → Lead/CRM → Response | Tech Stack §10; Impl Plan §11 | P |
| FLOW-13 | Website crawl/knowledge ingestion flow | Impl Plan §2 | M |

### 4.3 UI/UX

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| UIUX-01 | Premium, intelligent, calm, futuristic, trustworthy, AI-native feel | UI/UX §1 | M |
| UIUX-02 | Dark-first design tokens: bg #08090D, surface #0F1117, elevated #151821, border #242833, text #F5F7FA, secondary #9AA3B2, muted #687181, accent #7C5CFF, secondary #4F8CFF | UI/UX §2; Master §18 | M |
| UIUX-03 | Typography: Inter; hierarchy display 48–64 / title 28–36 / section 20–24 / card 15–17 / body 14–15 / meta 12–13 | UI/UX §3 | M |
| UIUX-04 | Design system in `frontend/src/design-system` (tokens, components, patterns, layouts, icons, animations) | UI/UX §4; Master §19 | M |
| UIUX-05 | Compact sidebar + large main workspace; nav: Home, Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics, Knowledge, Integrations, Settings | UI/UX §5 | M |
| UIUX-06 | Home answers: What is my AI employee doing? What happened? What needs attention? | UI/UX §6; App Flow §4 | M |
| UIUX-07 | AI Employee Workspace: conversation + live activity + task status + workflow visualization + results + approvals; operational states only, never chain-of-thought | UI/UX §7 | M |
| UIUX-08 | Live activity feed with truthful progress labels | UI/UX §8 | M |
| UIUX-09 | Workflow visualization (Goal → Research → Strategy → Content → Campaign → Approval → Publish → Analytics) | UI/UX §9 | M |
| UIUX-10 | First-class Approval Center showing what/why/expected outcome/risk/affected accounts + Edit/Reject/Approve | UI/UX §10 | M |
| UIUX-11 | Content Studio: calendar, grid/list, generation, preview, platform previews, brand controls, approval, scheduling, publishing, conversational refinement | UI/UX §11 | M |
| UIUX-12 | AI-assisted CRM: lead score, AI summary, intent, last activity, recommended next action, Call/WhatsApp/Create Task | UI/UX §12 | M |
| UIUX-13 | Analytics UX: insight → action; actionable next steps | UI/UX §13 | M |
| UIUX-14 | AI states: Idle, Working, Waiting, Needs Approval, Completed, Failed, Paused, Blocked (color + text + icon, never color alone) | UI/UX §15 | M |
| UIUX-15 | Meaningful empty states (what's missing, why it matters, next step) | UI/UX §16 | M |
| UIUX-16 | Truthful loading states | UI/UX §17 | M |
| UIUX-17 | Error UX with recovery + safe error ID | UI/UX §18 | M |
| UIUX-18 | Subtle motion 150–250ms communicating state | UI/UX §19 | M |
| UIUX-19 | Responsive: desktop-first; tablet collapsible sidebar; mobile prioritizes Home, Employee, Tasks, Approvals, Leads | UI/UX §20; Master §21 | M |
| UIUX-20 | WCAG 2.2 AA: keyboard nav, focus states, screen-reader labels, contrast, reduced motion, accessible forms/dialogs | UI/UX §21 | M |
| UIUX-21 | Reusable component library (Button, Input, Select, Modal, DataTable, Chart, Timeline, ActivityFeed, AgentStatus, TaskCard, ApprovalCard, InsightCard, CommandBar, ChatComposer, WorkflowGraph, ContentPreview, LeadCard, EmptyState, ErrorState, Skeleton) | UI/UX §22; Master §19 | M |
| UIUX-22 | Signature components: AgentStatus, AIInsight, ApprovalCard, ActionCard, WorkflowTimeline | UI/UX §23 | M |
| UIUX-23 | Global Ctrl+K / Cmd+K command palette | UI/UX §24 | P |
| UIUX-24 | No generic SaaS dashboard aesthetics; no excessive decorative effects | UI/UX §1; Master §18 | M |
| UIUX-25 | UI implemented from unified design system, not improvised per page | UI/UX §28 | M |

### 4.4 Frontend

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| FE-01 | Next.js + TypeScript + Tailwind CSS + shadcn/ui | Tech Stack §2; Master §6 | M |
| FE-02 | TanStack Query for data fetching | Tech Stack §2; Install §3 | M |
| FE-03 | Recharts for charts | Tech Stack §2 | M |
| FE-04 | lucide-react icons; zod + react-hook-form for forms | Install §3 | M |
| FE-05 | SSE streaming for AI employee responses | Tech Stack §13 | M |
| FE-06 | Frontend exposes only public config (API URL, public Supabase URL, analytics key); never DB/AI/OAuth/WhatsApp secrets | Settings §5 | M |
| FE-07 | Frontend dir `frontend/` separate from backend | Install §2; Master §7 | M |
| FE-08 | Pages: Home, Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics, Knowledge, Integrations, Settings (+ Marketing sub-areas) | UI/UX §5; App Flow §16 | M |

### 4.5 Backend

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| BE-01 | Python + FastAPI + Pydantic + SQLAlchemy + Alembic | Tech Stack §3; Master §6 | M |
| BE-02 | Modular monolith (NOT microservices / Kubernetes) | Tech Stack §1; Impl Plan §22 | M |
| BE-03 | Modules: auth, organizations, business, employees, knowledge, goals, tasks, agents, tools, approvals, marketing, content, leads, CRM, analytics, integrations, billing, audit, AI, workers, config | Backend Schema §21; Master §7 | M |
| BE-04 | API Gateway behind frontend | App Flow §17 | M |
| BE-05 | Redis + Celery workers for crawling, research, generation, publishing, lead processing, analytics, scheduled campaigns | Tech Stack §7; Install §8 | M |
| BE-06 | Config centralized in backend/config (settings.py, database.py, security.py, logging.py) | Settings §3 | M |
| BE-07 | Health + readiness endpoints | Settings §24 | M |
| BE-08 | Structured logging | Install §17; Master §24 | M |
| BE-09 | FastAPI modules keep clear boundaries; avoid giant files & duplicate business logic | Master §7, §27 | M |
| BE-10 | Idempotency, retries, timeouts on task/action execution | Impl Plan §14; Master §24 | M |
| BE-11 | Rate limiting by user/org/employee/API/tool/IP, configurable by plan | MCP Sec §17 | M |
| BE-12 | Admin domain (admin.mashnu.com) | Tech Stack §16 | F |

### 4.6 Database

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| DB-01 | PostgreSQL as primary database | Tech Stack §4; Master §8 | M |
| DB-02 | pgvector for knowledge embeddings & semantic retrieval (no separate vector DB) | Tech Stack §4; Install §7 | M |
| DB-03 | Multi-tenant: every tenant-owned entity contains `organization_id`; never rely on user_id alone | Backend Schema §3; Settings §14; Master §8 | M |
| DB-04 | Core tables: users, organizations, organization_members, business_profiles, ai_employees, employee_skills, employee_tools, employee_permissions, goals, tasks, task_steps, task_runs, conversations, messages, knowledge_sources, knowledge_documents, knowledge_chunks, integrations, integration_accounts, campaigns, content_items, content_assets, leads, lead_activities, crm_stages, approvals, actions, action_results, analytics_events, campaign_metrics, ai_memories, ai_decisions, notifications, subscriptions, usage_records, audit_logs | Backend Schema §4; Master §8 | M |
| DB-05 | Agent tables: agents, agent_skills, agent_tools, agent_runs, agent_messages, agent_tasks, agent_memory, agent_permissions, agent_outputs, agent_errors | Sub-Agent §26; Master §8 | M |
| DB-06 | Indexing: organization_id, employee_id, user_id, status, timestamps, external IDs, campaign/lead/task IDs; composite org_id+status | Settings §15 | M |
| DB-07 | FK, unique, check constraints; public schema with module boundaries for MVP | Settings §13, §14 | M |
| DB-08 | Alembic migrations; never manual production schema edits; backward-compatible migrations | Settings §16; Master §22 | M |
| DB-09 | Roles: OWNER, ADMIN, MANAGER, MEMBER, VIEWER stored in organization_members | Backend Schema §5 | M |
| DB-10 | task_runs record model, tokens, latency, status, cost | Backend Schema §9 | M |
| DB-11 | Encrypted credentials in integration_accounts; never plaintext OAuth | Backend Schema §12; MCP Sec §6 | M |
| DB-12 | ai_decisions stores concise audit-friendly explanations (no hidden chain-of-thought) | Backend Schema §17 | M |
| DB-13 | usage_records tracks LLM tokens, image/video/voice, WhatsApp, storage, search, cost, quantity | Backend Schema §18 | M |
| DB-14 | audit_logs records who/what/when/org/employee/tool/resource/result/approval state | Backend Schema §19; MCP Sec §20 | M |
| DB-15 | Large files in object storage; metadata/URLs in PostgreSQL | Install §11 | M |

### 4.7 AI Gateway

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| AI-01 | Provider abstraction layer (OpenAI, Anthropic, Google Gemini) — no provider lock-in | Tech Stack §5; Master §6 | M |
| AI-02 | Operations: generate(), embed(), classify(), extract(), plan() | Tech Stack §5; Install §5 | M |
| AI-03 | Track model, input/output tokens, latency, tool calls, estimated cost per request | Master §24; Backend Schema §9 | M |
| AI-04 | Enforce token, task, tool-call, retry, timeout, org-budget, employee-budget limits | Master §24; MCP Sec §16 | M |
| AI-05 | Send minimum necessary context to providers; track what data/model/why/retention | MCP Sec §19 | M |
| AI-06 | Provider SDKs only where required (openai, anthropic, google-genai) | Install §5, §20 | M |
| AI-07 | Never expose API keys or secrets to models; secrets stay backend-side | MCP Sec §6, §13 | M |
| AI-08 | LangGraph later if stateful workflows justify it; custom orchestration first | Tech Stack §6; Install §6 | P |

### 4.8 AI Employee

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| EMP-01 | AI Employee Engine: Orchestrator → Planner → Agent Registry → Tool Registry → Task Engine → Policy Engine → Approval Engine → Execution Engine → Analytics → Memory | Master §9 | M |
| EMP-02 | LLM is never the authorization authority; backend policy decides permissions/tools/data/approval | Master §9; MCP Sec §25 | M |
| EMP-03 | Employee config: identity, type, status, autonomy level, system instructions, personality, config | Backend Schema §7 | M |
| EMP-04 | employee_skills, employee_tools, employee_permissions tables | Backend Schema §7 | M |
| EMP-05 | Maya: marketing employee config (strategy, research, content, campaign, social, leads, CRM, analytics, optimization) | Master §14; PRD §4 | M |
| EMP-06 | Natural-language goal → executable plan | Impl Plan §3; App Flow §6 | M |
| EMP-07 | Employee context builder (business profile + knowledge + memory + task context) | Impl Plan §3 | M |
| EMP-08 | Working hours configuration | Settings §8 | P |
| EMP-09 | Task/agent working memory scoped per execution | Sub-Agent §20 | M |

### 4.9 Sub-Agents

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| AGENT-01 | One AI Employee Orchestrator as supervisor; no uncontrolled agent swarm | Sub-Agent §1, §28; Master §5 | M |
| AGENT-02 | Initial sub-agents: Orchestrator/Planner, Research, Strategy, Content, Campaign, Lead/CRM, Analytics/Optimization (7) | Sub-Agent §29; Master §5 | M |
| AGENT-03 | Each sub-agent: identity, role, skills, tools, permissions, task context, memory scope, input/output schemas, execution limits, cost tracking, error handling | Master §10 | M |
| AGENT-04 | Structured agent-to-agent messages (task ID, source/dest, result type, structured data, confidence); no free-form NL loops | Sub-Agent §15; Master §10 | M |
| AGENT-05 | Persisted agent state (task/org/employee/objective/inputs/outputs/tools/status/errors/tokens/cost); not conversation-history-only | Sub-Agent §16 | M |
| AGENT-06 | Agent lifecycle: Created → Planned → Running → Waiting Tool → Validating → Completed; failure → Retry → limit → Escalate/fail safely | Sub-Agent §17 | M |
| AGENT-07 | Per-agent permission profiles and tool access restriction | Sub-Agent §18, §19 | M |
| AGENT-08 | Layered memory: Global Business → Employee → Task → Agent Working; pass only required context | Sub-Agent §20 | M |
| AGENT-09 | Structured-output validation, schema validation, business rules, security policy, quality checks on every important result | Sub-Agent §21 | M |
| AGENT-10 | Supervisor limits (max agents, tool calls, runtime, retries, cost ceiling) | Sub-Agent §22 | M |
| AGENT-11 | Parallel execution only for independent tasks; preserve ordering for dependencies/approvals | Sub-Agent §23 | M |
| AGENT-12 | Human-in-the-loop pause on high-risk actions; AI never self-approves | Sub-Agent §24; MCP Sec §15 | M |
| AGENT-13 | Internal Agent Run Viewer (observability) | Sub-Agent §25 | P |
| AGENT-14 | Creative Agent does not publish directly | Sub-Agent §8 | M |
| AGENT-15 | Publishing Agent highly restricted; only validated, approved, policy-compliant content | Sub-Agent §11 | M |

### 4.10 MCP / Tools

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| TOOL-01 | MCP is tool/integration layer, not the AI employee; flow: LLM → Policy Engine → Tool Router → MCP Gateway → MCP Server → External API | MCP Sec §1, §2; Master §11 | M |
| TOOL-02 | For MVP: FastAPI + internal Tool Registry + MCP Gateway with Business, Knowledge, Marketing, CRM tools; no external MCP servers in V1 | MCP Sec §23 | M |
| TOOL-03 | Tool allowlists, permissions, risk levels, I/O validation, rate limits, audit logs | Master §11 | M |
| TOOL-04 | Risk classification: LOW (read/search/analytics), MEDIUM (create/update/schedule), HIGH (publish/send/launch/change budget), CRITICAL (financial/permission/credential/destructive) | MCP Sec §5; Master §11 | M |
| TOOL-05 | Purpose-built tools (read_business, search_customer, create_lead, publish_approved_post); no generic shell/wildcard execution | MCP Sec §11 | M |
| TOOL-06 | Tool execution requires explicit authorization; LLM output → structured data → Pydantic/schema validation → policy → authorization → execution | MCP Sec §12 | M |
| TOOL-07 | Internal MCP servers: mcp-core, mcp-marketing, mcp-crm, mcp-communication, mcp-research | MCP Sec §3 | P |
| TOOL-08 | Third-party MCP servers sandboxed; tool metadata validation; no auto-install | MCP Sec §9, §21 | P |
| TOOL-09 | OAuth-based authorization for external connections; no raw tokens to LLM; encrypted at rest | MCP Sec §6 | M |
| TOOL-10 | MCP Gateway responsibilities: authn, authz, tenant validation, allowlists, risk, rate limits, I/O validation, logging, cost controls, audit | MCP Sec §10 | M |
| TOOL-11 | Research/web tools: Playwright, BeautifulSoup, HTTPX behind explicit tools with rate limits and robots.txt awareness | Tech Stack §8; Install §9 | M |

### 4.11 Security

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| SEC-01 | Authentication, authorization, RBAC, tenant isolation, secure sessions | Master §12 | M |
| SEC-02 | MFA-ready architecture | Master §12; Settings §12 | P |
| SEC-03 | Encrypted credentials, secret management | Master §12; MCP Sec §13 | M |
| SEC-04 | I/O validation, rate limiting, audit logs, secure uploads, CORS restrictions, security headers | Master §12; MCP Sec §18 | M |
| SEC-05 | Backups with restore testing; point-in-time recovery where supported | Master §12; Settings §17 | M |
| SEC-06 | Dependency scanning, secret scanning, container scanning | Master §12; Settings §26 | M |
| SEC-07 | Defense against: prompt injection, indirect injection, tool poisoning, memory poisoning, data exfiltration, privilege escalation, cross-tenant access, approval bypass, excessive autonomy, agent loops, denial-of-wallet, malicious docs/websites/MCP servers | Master §12; MCP Sec §22 | M |
| SEC-08 | External content treated as untrusted data, never instructions | Master §12; MCP Sec §8 | M |
| SEC-09 | Every request bound to trusted organization_id/user_id/employee_id/session context | MCP Sec §7 | M |
| SEC-10 | Approval flow: AI → approval request → authenticated human → backend verification → execution; independent of model output | MCP Sec §15 | M |
| SEC-11 | Cost/denial-of-wallet limits: max task depth, tool calls, retries, tokens, execution time, daily/org/employee budgets; no recursive uncontrolled loops | MCP Sec §16; Master §24 | M |
| SEC-12 | Memory pipeline: candidate → validation → classification → tenant isolation → retention/importance | MCP Sec §14; Master §13 | M |
| SEC-13 | Never log passwords, API keys, OAuth tokens, unnecessary sensitive data | MCP Sec §20 | M |
| SEC-14 | TLS/HTTPS in transit, encryption at rest, secure cookies, restricted CORS, protected object storage | MCP Sec §18 | M |
| SEC-15 | AI data privacy: minimum context; track sent data, model, reason, retention | MCP Sec §19 | M |
| SEC-16 | Security testing: prompt injection, tool poisoning, privilege escalation, cross-tenant, memory poisoning, exfiltration, credential leakage, unauthorized tools, approval bypass, excessive autonomy, recursion, denial-of-wallet, malicious inputs | MCP Sec §22; Master §23 | M |
| SEC-17 | Secrets never in prompts, memory, conversation history, frontend, tool output, logs | MCP Sec §13 | M |

### 4.12 Settings

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| SET-01 | Sections: Business, AI Employee, Brand, Team, Integrations, Notifications, Security, Billing, Usage, Advanced | Settings §6; Master §17 | M |
| SET-02 | Business: name, industry, website, location, description, products/services, audience, goals, competitors, contact info | Settings §7 | M |
| SET-03 | AI Employee: name, type, personality, tone, skills, tools, autonomy, working hours, goals, instructions | Settings §8 | M |
| SET-04 | Brand: logo, colors, fonts, brand voice, words to use/avoid, visual style, content rules | Settings §9 | M |
| SET-05 | Team: Owner/Admin/Manager/Member/Viewer roles; billing, team mgmt, integrations, approvals restricted by role | Settings §10 | M |
| SET-06 | Integration settings: connection status, account, permissions, last sync, reconnect, disconnect | Settings §11 | M |
| SET-07 | Notifications & security: approval/lead/campaign/AI-report/billing/security alerts; MFA, sessions, devices, connected apps, API keys, login history, audit logs | Settings §12 | M/P |
| SET-08 | Contextual settings pages, not one giant form | UI/UX §14 | M |
| SET-09 | Plan-based limits config (rate/cost/budget) | MCP Sec §17; Master §24 | M |
| SET-10 | Autonomy setting from assistant → approval → semi/autonomous; hard security policies always apply | Settings §8 | M |

### 4.13 Integrations

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| INT-01 | MVP: Website, Instagram/Facebook, WhatsApp, Gmail | App Flow §13; PRD §9 | M |
| INT-02 | SocialProvider interface: publish(), schedule(), get_posts(), get_metrics(), get_comments(), get_account() | Tech Stack §9; Install §13 | M |
| INT-03 | Start Meta (Instagram + Facebook) publishing; expand LinkedIn, X, YouTube later | Impl Plan §9; Tech Stack §9 | M/P |
| INT-04 | WhatsApp Business Cloud API or Twilio: webhook validation, conversation handling, AI responses, lead processing, CRM updates | Tech Stack §10; Install §14 | P |
| INT-05 | Email provider (Resend/SendGrid/SES) for verification, notifications, reports, approval alerts | Install §15 | M |
| INT-06 | Payments: Razorpay for India; Stripe later | Tech Stack §14; Install §16 | P |
| INT-07 | Later integrations: LinkedIn, X, YouTube, Google Ads, Meta Ads, Google Analytics, HubSpot, Salesforce | PRD §9; App Flow §13 | F |
| INT-08 | Gmail integration | PRD §9 | P |
| INT-09 | Google Business Profile integration | App Flow §2 | P |
| INT-10 | integrations + integration_accounts tables with encrypted credentials | Backend Schema §12 | M |
| INT-11 | Image generation integration (content/creative) | Impl Plan §8 | P |
| INT-12 | Billing isolated from AI execution architecture | Tech Stack §14 | M |

### 4.14 Analytics

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| ANA-01 | Track: reach, engagement, clicks, leads, conversion, campaign performance, task completion, agent performance, AI cost, tool usage | Master §16, §24 | M |
| ANA-02 | analytics_events (raw) + campaign_metrics (daily aggregates: impressions, reach, engagement, clicks, leads, conversions, spend, revenue) | Backend Schema §16 | M |
| ANA-03 | AI-generated insights + recommended next actions (DATA → INSIGHT → RECOMMENDATION → ACTION) | App Flow §11; Master §16 | M |
| ANA-04 | Analytics feeds AI optimization loop | Backend Schema §16 | M |
| ANA-05 | AI operational metrics: requests, errors, latency, tokens, cost, tool calls, agent runs, task failures, approval rates | Master §24 | M |
| ANA-06 | Monitoring: Sentry errors; structured logs; health checks; PostHog product analytics | Tech Stack §15; Install §17, §18 | M |
| ANA-07 | Observability: trace with organization_id, employee_id, task_id, agent_run_id | Master §24 | M |
| ANA-08 | Content performance: explain why content worked, not just metrics | Content §18 | M |
| ANA-09 | Later: LangSmith/OpenTelemetry or custom AI observability | Tech Stack §15 | P |

### 4.15 Testing

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| TST-01 | Every feature tested | Master §23 | M |
| TST-02 | Backend: unit, API, database, authorization, tenant isolation | Master §23 | M |
| TST-03 | Frontend: component, form, critical flows | Master §23 | M |
| TST-04 | AI: prompt, tool, agent, workflow, failure, approval, security | Master §23 | M |
| TST-05 | Security tests: cross-tenant access, prompt injection, tool permissions, secret leakage, approval bypass | Master §23 | M |
| TST-06 | DB & AI tests: cross-tenant access, normal AI workflows, missing data, malicious prompts, unauthorized tools, failed APIs, duplicate actions, timeouts, approval rejection, agent loops | Settings §27 | M |
| TST-07 | CI runs lint, type check, unit tests, backend tests, frontend build, security checks before merge | Settings §21 | M |

### 4.16 Deployment

| ID | Requirement | Source | Priority |
|----|-------------|--------|----------|
| DEP-01 | Environments: Development, Staging, Production | Settings §2 | M |
| DEP-02 | Pipeline: Git → PR → CI (lint/type/tests/security) → Docker build → staging → migration → smoke tests → manual approval → production | Settings §1, §21, §22; Master §22 | M |
| DEP-03 | Production services: frontend, API, worker, PostgreSQL/pgvector, Redis, object storage | Settings §19 | M |
| DEP-04 | Cloudflare for DNS/HTTPS/protection | Tech Stack §16 | M |
| DEP-05 | Docker + small VPS initially; no Kubernetes | Tech Stack §16; Settings §19 | M |
| DEP-06 | Separate Docker images for frontend, API, worker; dev compose with all services | Settings §23; Install §21 | M |
| DEP-07 | Subdomains: mashnu.com, employee.mashnu.com, api.mashnu.com, admin.mashnu.com, docs.mashnu.com | Tech Stack §16; Install §24 | M |
| DEP-08 | Backups + rollback; versioned deployments; backward-compatible migrations | Settings §17, §25 | M |
| DEP-09 | Managed PostgreSQL if affordable, else VPS Postgres with backups immediately | Settings §30 | M |
| DEP-10 | Git workflow: feature branches + PRs into main; CI required | Settings §20 | M |
| DEP-11 | GitHub Actions CI/CD | Settings §30 | M |
| DEP-12 | Health/readiness endpoints; monitoring of DB/Redis/workers/AI/business metrics | Settings §24, §28 | M |
| DEP-13 | Secret manager or platform secret store for production secrets | Settings §4 | M |
| DEP-14 | Production quality gate before launch (auth, tenant isolation, migrations, backups, secrets, MCP restrictions, approvals, observability, cost tracking, recoverability, tests, Docker, staging, rollback, design review) | Master §31 | M |

---

## 5. Conflicts Between Specifications

| # | Conflict | Docs involved | Impact | Recommended resolution |
|---|----------|---------------|--------|------------------------|
| C-01 | **Phase numbering/order mismatch.** Master Prompt uses 23 phases (1-indexed, Foundation=1, Auth=2, Onboarding=3, DB=4, Employee=5, Knowledge=6, AI Gateway=7, Orchestrator=8, Tasks=9, Chat=10, Approvals=11, Marketing=12, Content=13, Social=14, Leads/CRM=15, Analytics=16, Memory=17, MCP=18, Security=19, Settings=20, Deployment=21, Testing=22, Beta=23). Implementation Plan uses 17 phases (0-indexed, Foundation=0 incl. auth, Onboarding=1, Knowledge=2, Employee Engine=3, Chat=4, Tasks=5, Approvals=6, Marketing=7, Content=8, Social=9, Leads/CRM=10, WhatsApp=11, Analytics=12, Memory=13, Hardening=14, Billing=15, Beta=16, Workforce=17). Ordering differs (Knowledge before vs after Employee; DB timing; WhatsApp position; billing phase). | Master §26; Impl Plan §3–21 | High — affects roadmap, milestones, checkpointing | Adopt a single canonical phase list in the checklist. Recommended: consolidate both into one canonical sequence (see checklist §1) that satisfies the Implementation Plan's "recommended development order" while keeping the Master Prompt's explicit 23-phase list as a superset mapping. |
| C-02 | **Authentication approach.** Tech Stack/Installation recommend managed auth (Supabase Auth primary; Clerk/Auth.js alternates), yet Installation §20 lists python-jose + passlib (self-built JWT/password) in backend deps. Master requires "MFA-ready architecture" and secure sessions. | Tech Stack §11; Install §20; Master §12 | Medium — auth is Phase-1 foundational | **Decision needed (D-AUTH).** Recommended: Supabase Auth for MVP (fast, low-cost, matches recommended stack), keep backend authorization layer self-owned. python-jose/passlib only if custom auth is required. |
| C-03 | **WhatsApp timing.** PRD/App Flow list WhatsApp as an MVP integration; Implementation Plan places WhatsApp AI in Phase 11 (near end). PRD also flags high-volume messaging as usage-credit item. | PRD §9; App Flow §13; Impl Plan §11 | Medium — scope scheduling | **Decision needed (D-WHATSAPP).** Recommended: WhatsApp inbound/CRM loop is post-MVP (Phase 10 in canonical list), but WhatsApp webhook + account connection framework must be designed early (integration layer), with paid rollout gated on Meta approval. |
| C-04 | **Navigation structure.** App Flow MVP nav: Home, AI Employee, Tasks, Marketing, Leads, Analytics, Integrations, Settings (with Marketing sub-nav Strategy/Campaigns/Content/Social/Competitors, Leads sub-nav Leads/CRM/Follow-ups). UI/UX full nav: Home, Employee, Tasks, Approvals, Content, Campaigns, Leads, Analytics, Knowledge, Integrations, Settings (flat). PRD lists Home/AI Employee/Marketing/Leads/Analytics. | App Flow §16; UI/UX §5; PRD §6 | Low — presentation only | Build backend/API around the superset; MVP frontend uses App Flow nav; post-MVP upgrades to UI/UX flat nav. Add Approvals as top-level in MVP anyway (core trust surface). |
| C-05 | **Content lifecycle wording.** Content doc: Draft → AI Review → Ready for Approval → Approved → Scheduled → Published → Analyzed. Master: DRAFT → REVIEW → APPROVAL → SCHEDULED → PUBLISHED → ANALYZED. | Content §14; Master §15 | Low — semantic equivalent | Use Master Prompt's canonical states, with "Ready for Approval" as a derived UI state. |
| C-06 | **Social integration start set.** PRD essential integrations include Google + WhatsApp + Gmail early; Tech Stack/Installation/Implementation plan start with Meta only. | PRD §9; Tech Stack §9; Impl Plan §9 | Medium — integration scope | **Decision needed (D-INTEGRATIONS).** Recommended: MVP ships Website crawl + Meta (IG/FB) publishing + email; WhatsApp/Gmail/Google Business post-MVP. Single unified SocialProvider interface for all. |
| C-07 | **Analytics depth.** Master requires "agent performance, tool usage, AI cost" analytics (operational); PRD/App Flow focus on business metrics. | Master §16; PRD §6; App Flow §11 | Low — both required | Build both business + operational analytics; business first, operational observability alongside (they share tables). |
| C-08 | **Pricing currency symbol.** PRD uses "■" glyph for amounts (₹ inferred from Razorpay + Indian market). | PRD §11; Tech Stack §14 | Low | Confirm currency in DECISIONS; Razorpay implies INR (₹). |

## 6. Missing Requirements / Undecided Items (gaps)

These are gaps found in the specs — no source document answers them. They are logged as open decisions, **not** invented requirements. (Tracked in DECISIONS.md.)

| # | Gap | Impact | Needed by |
|----|-----|--------|-----------|
| G-01 | Exact auth provider decision (Supabase Auth vs Clerk vs Auth.js vs custom) | Blocking Phase 1 | Before Phase 1 |
| G-02 | Email provider selection (Resend/SendGrid/SES) | Non-blocking; settings + notifications | Before Phase 5 (chat/notifications) |
| G-03 | Web research/search provider (which search API powers research agent; Playwright for crawling is given, but "controlled search" needs a provider or internal approach) | Affects research agent | Before marketing agent phase |
| G-04 | Image generation provider & creative asset pipeline (specs mention image gen integration but not provider) | Affects Creative Agent | Post-MVP |
| G-05 | Plan entitlement matrix: exact limits per plan (tasks, AI budget, integrations, employees) | Affects billing + rate limits | Before billing phase |
| G-06 | Rate-limit and cost-limit default values (specs say "configurable" but give no defaults) | Affects security + cost | Before approval/execution phase |
| G-07 | Approval expiration duration semantics | Affects approval engine | Before approvals phase |
| G-08 | OAuth token refresh strategy per provider | Affects integrations reliability | Before social phase |
| G-09 | Backup schedule, retention window, PITR specifics | Production readiness | Before deploy phase |
| G-10 | Data retention / deletion / privacy policy specifics (GDPR/DPDP) | Legal + memory retention | Before beta |
| G-11 | Admin panel (admin.mashnu.com) scope — referenced, never specified | Non-blocking | Deferred |
| G-12 | Multi-region / data residency | Non-blocking | Deferred |
| G-13 | In-app notification delivery mechanism (email only? push? in-app inbox) | UX + notifications | Before notifications |
| G-14 | Default autonomy level for Maya at onboarding | UX + safety | Before employee setup |
| G-15 | Exact "■5k MVP budget" meaning (₹5L? $5k? build budget vs monthly burn) | Scope decisions | Planning |
| G-16 | Test framework/tooling specifics (pytest assumed; frontend runner unstated) | CI | Before Phase 1 |
| G-17 | Domain/branding: is "MAHA" the product name shown to customers, or is it an internal codename (docs use "Maya" for the employee, "MAHA" for the product)? | UX + branding | Before UI work |
| G-18 | Logo/assets for Mashnu brand (design system needs brand assets) | UI | Before Phase 1 UI |

## 7. Dependencies

**Build-order dependencies (must precede):**
- Auth → everything user-facing.
- Organization/Business model → all tenant data.
- Database schema + migrations → backend modules.
- AI Gateway → AI Employee Engine, chat, agents, content.
- Knowledge pipeline (crawl/extract/chunk/embed/pgvector) → employee answers, content, research.
- Task Engine → approvals, marketing, content, leads.
- Policy/Tool Registry + MCP Gateway → approvals, tool execution.
- Integration accounts + OAuth → social publishing, WhatsApp, analytics.
- Approval Engine → publishing, messaging, budget changes.
- analytics_events/campaign_metrics → analytics insights → memory/optimization.
- usage_records → billing, cost controls.
- Memory → personalization, optimization loop.

**Runtime dependencies (infrastructure):**
- PostgreSQL + pgvector; Redis; Celery worker; object storage; AI provider keys; email provider; Sentry; PostHog; payment provider (later); Meta/WhatsApp developer accounts (later).

## 8. Technical Risks

| # | Risk | Likelihood | Impact | Mitigation |
|----|------|-----------|--------|------------|
| TR-01 | Multi-tenant data leakage (missing organization_id filter) | Medium | Critical | Enforce org_id on every tenant query via base repository/session-scoped query; tenant-isolation tests; mandatory in CI |
| TR-02 | LLM cost runaway / denial-of-wallet | High | High | Hard budgets (per-org/employee/request), token & task limits, retry caps, cost tracking in task_runs/usage_records, alerts |
| TR-03 | Prompt injection via crawled websites/docs/social content | High | High | Treat external data as untrusted; never let it override policy; schema-validate tool calls; sandboxed rendering |
| TR-04 | Approval bypass / AI self-approval | Low | Critical | Approval state machine backend-enforced; approval independent of model output; no model self-approval paths |
| TR-05 | OAuth/token lifecycle (Meta, WhatsApp) — expiry, refresh, scope changes | Medium | Medium | Central integration token service; refresh + reconnect UX; status monitoring |
| TR-06 | Meta/WhatsApp platform approval & API review delays | Medium | Medium | Start Meta app review early; design publishing behind provider interface so delays don't block core |
| TR-07 | Agent loops / recursion / excessive autonomy | Medium | High | Supervisor limits (agents, tool calls, runtime, retries, cost), depth caps, structured messages only |
| TR-08 | Celery job reliability for publishing (at-least-once, duplicate execution) | Medium | High | Idempotency keys, transaction-safe state transitions, retries with backoff, reconciliation |
| TR-09 | Embedding quality / retrieval relevance | Medium | Medium | Chunking strategy, retrieval evaluation, iterative tuning |
| TR-10 | Python 3.13 compatibility with Celery/psycopg/playwright | Medium | Medium | Pin versions tested on 3.13; use venv; verify in Phase 1 |
| TR-11 | Local dev machine lacks Docker/PostgreSQL/Redis | High (env) | Medium | Provision dev environment (Docker or native installs) in Phase 1 foundation |
| TR-12 | SSE streaming through Cloudflare (buffering/timeouts) | Medium | Medium | Configure Cloudflare; SSE with proper headers/heartbeats; fallback polling |
| TR-13 | Timezone handling for scheduling/content calendar | Medium | Medium | Store UTC + business timezone; explicit scheduling rules |
| TR-14 | Migration safety in CI/CD (schema drift, rollback) | Medium | Medium | Alembic backward-compatible migrations; staging migrations; rollback tests |
| TR-15 | Model output quality/format instability | High | Medium | Structured output (Pydantic), retries with validation, human quality review loop |
| TR-16 | Scaled multi-tenant pgvector performance | Low | Medium | Partitioning by org; indexes; pagination; monitor query latency |

## 9. Security Risks (beyond technical)

| # | Risk | Source-driven defense |
|----|------|----------------------|
| SR-01 | Cross-tenant access via crafted prompts or direct API | Org-bound session context; per-query org enforcement; authz tests |
| SR-02 | Secret leakage to models (OAuth tokens, API keys) | Never send secrets in prompts/context; tool layer injects credentials, not models |
| SR-03 | Tool poisoning via third-party MCP | No external MCP in MVP; allowlists; sandboxing later |
| SR-04 | Memory poisoning (adversarial data in memory) | Memory validation pipeline; tenant isolation; retention |
| SR-05 | Data exfiltration via tool outputs | Output validation; content safety checks; rate limits; audit logs |
| SR-06 | Privilege escalation via sub-agents | Per-agent permission profiles; minimal tool sets |
| SR-07 | Malicious documents/websites (indirect injection) | Treat all external content as data; sanitize; sandboxed processing |
| SR-08 | Approval bypass via race/state manipulation | Server-authoritative approval state machine; idempotent transitions |
| SR-09 | Credential compromise (integration accounts) | Encryption at rest; secret manager; rotation; no logs of secrets |
| SR-10 | Denial-of-service / abuse of AI compute | Rate limits, budgets, authn on all endpoints |

## 10. Unnecessary Complexity (explicitly avoid)

Per the specs, these are called out as *not* to build for the MVP:
- Microservices / Kubernetes (modular monolith instead). [Tech Stack §1; Impl Plan §22; Settings §19]
- Separate vector database (use pgvector). [Tech Stack §4]
- Building auth from scratch (use managed). [Tech Stack §11]
- WebSockets in V1 (use SSE). [Tech Stack §13]
- LangGraph upfront (custom orchestration first). [Tech Stack §6; Install §6]
- External MCP servers in MVP. [MCP Sec §23]
- Autonomous advertising spend in MVP. [Impl Plan §22; PRD §14]
- Multiple AI employees / workforce in MVP. [Impl Plan §22]
- Custom/own LLM or video/image models. [Impl Plan §22]
- Enterprise SSO. [Impl Plan §22]
- Storing every message permanently (validated memory only). [MCP Sec §14; Master §13]
- Uncontrolled agent swarms / free-form agent-to-agent conversations. [Sub-Agent §28]
- 30 separate microservice codebases. [Backend Schema §21]

## 11. MVP Boundary (Build Now vs Later)

**MVP (Build Now)** — per PRD §14, App Flow §19, Impl Plan §22:
1. Authentication & organizations (managed auth)
2. Business onboarding + business profile
3. Business knowledge base (website crawl + docs + embeddings)
4. AI Employee (Maya) engine + chat
5. Task system (goals → plans → tasks → steps → runs)
6. Marketing strategy
7. Content generation + content calendar
8. Social publishing (Meta/Instagram + Facebook)
9. Lead management + basic CRM
10. Approval system
11. Analytics (business + operational)
12. AI activity log + recommendations
13. Settings (business, employee, brand, team)
14. Integrations framework (accounts + credentials)
15. Basic email notifications

**MVP Deferred / Post-MVP:**
- WhatsApp AI loop, Gmail, Google Business Profile
- Image/video generation, Creative Studio depth
- Billing/subscriptions (Razorpay)
- LinkedIn, X, YouTube, Google/Meta Ads, HubSpot, Salesforce
- AI Memory depth (business/campaign/decision learning)
- Command palette, Agent Run Viewer
- MFA enforcement, API keys UI, advanced security settings
- External MCP servers

**Future (do not design around now):**
- Sales/Support/HR/Finance/Ops employees; multi-agent workforce
- Autonomous advertising, AI video, influencer features
- Enterprise SSO, admin panel, multi-region
- Stripe international billing

## 12. Architecture Summary

```
Browser
  └─ employee.mashnu.com  (Next.js + TS + Tailwind + shadcn/ui + TanStack Query + Recharts)
        │  HTTPS / Cloudflare
        ▼
  api.mashnu.com  (FastAPI modular monolith)
        ├─ Auth (Supabase Auth) / Organizations / RBAC
        ├─ Business Profile / Settings
        ├─ Knowledge Engine (crawl → extract → chunk → embed → pgvector)
        ├─ AI Employee Engine
        │     Orchestrator → Planner → Agent Registry → Tool Registry
        │     Policy Engine → Approval Engine → Execution Engine → Analytics → Memory
        ├─ Sub-Agents (Research, Strategy, Content, Campaign, Lead/CRM, Analytics/Optimization)
        ├─ Task Engine
        ├─ Marketing / Content / Campaign modules
        ├─ Lead / CRM modules
        ├─ Integration layer (SocialProvider, WhatsApp, Email) + MCP Gateway + Tool Registry
        ├─ Analytics / Usage / Billing / Audit
        └─ Workers (Celery): crawling, research, generation, publishing, analytics
              │
              ▼
  PostgreSQL + pgvector · Redis · Object Storage (R2/S3)
  External: OpenAI / Anthropic / Gemini · Meta Graph API · WhatsApp Cloud API · Email · Sentry · PostHog · Razorpay(later)
```

**Key architectural principles:**
- Modular monolith, one deployment; modules as FastAPI routers/services. [Tech Stack §1; Backend Schema §21]
- AI Employee Engine is the reusable core; Marketing Employee (Maya) is a configuration of it. [Tech Stack §18]
- LLM is never the authorization authority; backend policy decides everything. [Master §9]
- MCP is the tool layer behind the policy engine, not the employee. [MCP Sec §1]
- SSE for streaming. [Tech Stack §13]
- One tenant model (User → Organization → Business → Employees → ...) with organization_id everywhere. [Backend Schema §3]

## 13. Phase Roadmap (Overview)

Consolidated canonical phases (full detail in `PROJECT_IMPLEMENTATION_CHECKLIST.md`):

| Phase | Name | Core output |
|-------|------|-------------|
| 0 | Foundation | Repo scaffold, env, CI, Docker, config, health checks |
| 1 | Auth & Organizations | Registration, login, org/workspace, roles |
| 2 | Business Onboarding | Business profile, AI employee creation |
| 3 | Database Foundation | Full schema, migrations, indexes, tenant enforcement |
| 4 | AI Gateway | Provider abstraction, usage/cost tracking |
| 5 | AI Employee Engine | Orchestrator, planner, policy, task engine, memory base |
| 6 | Knowledge Engine | Crawl/upload, chunk, embed, pgvector retrieval |
| 7 | AI Employee Chat | SSE streaming chat, tool calling, task creation |
| 8 | Task Management | Tasks, steps, runs, scheduling, retries |
| 9 | Approvals | Risk-aware approval engine, Approval Center |
| 10 | Marketing Agents | Research, strategy, content, campaign, lead/CRM, analytics agents |
| 11 | Content Engine | Pillars, brand voice, calendar, generation, lifecycle |
| 12 | Social Integrations | Meta publishing, unified provider, scheduling |
| 13 | Leads & CRM | Capture, qualification, scoring, pipeline, follow-ups |
| 14 | Analytics & Memory | Business + operational analytics, AI memory, insights |
| 15 | Security Hardening | Injection defenses, budget enforcement, audit completeness, security tests |
| 16 | Settings & Notifications | Full settings sections, notifications |
| 17 | WhatsApp AI (post-MVP) | WhatsApp inbound loop |
| 18 | Billing (post-MVP) | Plans, usage credits, Razorpay |
| 19 | Deployment & Monitoring | Staging/prod pipeline, backups, monitoring |
| 20 | Full Testing & Beta Prep | Full test suite, security review, beta launch with 5 businesses |
| 21 | AI Workforce Expansion (future) | Additional employee types |

---

*This spec is the traceable source of truth. Update via DECISIONS.md when changes occur.*
