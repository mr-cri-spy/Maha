# PHASE 3 — Database Foundation + Business Data

**Plan only — no implementation yet. Phase 2 (`785f67c`) is NOT modified.**

**Sources read:** `MASTER_PROMPT.md` (MAHA_Master_Prompt_OpenCode.pdf), `docs/00_MASTER_SPEC.md`, Backend Schema PDF §1–§22, Implementation Plan PDF §1–§24, Settings/Database/Deployment PDF §1–§31, Sub-Agent Architecture PDF §1–§30, `docs/DECISIONS.md`, `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md` (Phase 3), and the live Phase 1/2 code (`app/models/*`, `app/modules/auth/*`, `app/modules/organizations/*`, `app/modules/audit/*`, `config/database.py`, migration `a1b2c3d4e5f6`).

---

## 1. Intent & Scope framing

The canonical checklist (Phase 3 "Database Foundation", D-01) asks for "all core tables (DB-04) + agent tables (DB-05) + pgvector + indexes + constraints". **It also mandates phase gating**: *"Do not build everything at once"* (Master §25), *"do not start a phase until its entry criteria pass"* (Checklist footer), and *"record deviations in DECISIONS.md"*. The Master Prompt implementation order assigns every table family a later **owning phase**:

| Owning phase (canonical) | Tables it creates |
|---|---|
| 6 — Knowledge Engine | knowledge_sources, knowledge_documents, knowledge_chunks |
| 7 — AI Employee Chat | conversations, messages |
| 8 — Task Management | tasks, task_steps, task_runs (checklist explicitly lists tables in Phase 8 deliverables, incl. `goals`) |
| 9 — Human Approval | approvals, actions, action_results |
| 10/11 — Marketing & Content | campaigns, content_items, content_assets |
| 12 — Social Integrations | integrations, integration_accounts |
| 13 — Leads & CRM | leads, lead_activities, crm_stages |
| 14 — Analytics & Memory | analytics_events, campaign_metrics, ai_memories, ai_decisions |
| 16 — Settings & Notifications | notifications |
| 18 — Billing | subscriptions, usage_records |

**Therefore this plan does NOT create every DB-04 table up front.** Phase 3 ships the **Foundation + Business Data** slice (identity hardening + tenant-enforcement infrastructure + the business/employee/goal domain) and defers each other table family to its owning phase's additive migration. This is the recommended reading of "do not blindly implement every entity when specs assign them to later phases". The full-wave alternative is documented as an **open decision (O-P3-SCOPE)**.

---

## 2. Existing Phase 1/2 foundation to build on

- `users`, `organizations`, `organization_members`, `audit_logs` exist (migration `a1b2c3d4e5f6`, additive, backward-compatible).
- `TenantMixin` tags tenant tables with `organization_id` (`Integer`, `index=True`, nullable=False) but currently **no FK and no DB-level CHECK**.
- Authorization is fully DB-derived: `get_org_context` (404 for non-members), `require_role`, role ladder in `app/models/roles.py` (D-AUTH). Never trust client-supplied org/role/permissions.
- Lazy engine/session seam (`get_engine`, `reset_engine`), DB-agnostic tests (SQLite in-memory default; `TEST_DATABASE_URL` → shared PostgreSQL with truncation between tests). CI backend job runs migrations + tests against a `postgres:16` service container.
- `record_audit` in `app/modules/audit/service.py` is the append-only audit path; `audit_logs` deliberately stores `organization_id`/`user_id` **without** FKs so audit rows survive parent deletion.
- pyproject deps: `pyjwt`, `sqlalchemy 2.0`, `alembic`, `psycopg` (binary). **`pgvector` Python driver not yet installed.**

---

## 3. Design conventions (apply to every Phase 3 table)

| Concern | Convention |
|---|---|
| Primary key | `id INTEGER` autoincrement (`IntPkMixin`) for all Phase 3 tables — consistent with Phase 2. `BIGINT` for high-volume tables created later (`analytics_events`, `messages`, `usage_records`) — see O-P3-BIGINT. |
| Timestamps | `created_at` / `updated_at` `timestamptz`, UTC (`TimestampMixin`/`utcnow`). Never naive local time (TR-13). |
| Tenant key | `organization_id INT NOT NULL` → FK `organizations.id ON DELETE CASCADE`, indexed (strengthened `TenantMixin`). |
| Actor audit | `created_by_user_id` (`INT NULL`, FK `users.id ON DELETE SET NULL`) on any user-asserted row, so data survives user deletion. |
| Enums | `VARCHAR` + **CHECK constraint** (portable across SQLite/PostgreSQL; avoids SA Enum migration churn). Values validated by Pydantic too. |
| Flexible config | `JSONB` via `JSON().with_variant(postgresql.JSONB, "postgresql")` so SQLite tests still work (PostgreSQL-compat requirement). |
| Money/numbers | `NUMERIC(14,2)`; never `float` for money, budgets, scores. |
| Soft delete | Not required by any spec. Default = hard delete + audit trail. See §12. |
| Auto-run patterns | Service layer + `record_audit`, never DB triggers for business side-effects. |
| Migration discipline | Additive, backward-compatible, create-only; downgrade tested; never manual production schema edits (DB-08). |

---

## 4. Required entities — Phase 3 in-scope set

### 4.1 `business_profiles` (Backend Schema §6) — 1:1 with organization
"Business brain": profile of the customer's business feeding every AI decision.

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | **UNIQUE** — one active business profile per tenant |
| `created_by_user_id` | INT NULL, FK SET NULL | |
| `business_name` | VARCHAR(255) NOT NULL | display name (workspace name stays on `organizations`) |
| `industry` | VARCHAR(120) NOT NULL | |
| `description` | TEXT | |
| `website` | VARCHAR(2048) | |
| `location` | JSONB | structured address `{line,city,state,country,postal}` |
| `timezone` | VARCHAR(64) NOT NULL default `'UTC'` | scheduling correctness (TR-13) |
| `target_audience` | JSONB | personas/segments |
| `products_services` | JSONB | array of offerings |
| `usp` | TEXT | unique selling proposition |
| `brand_story` | TEXT | |
| `brand_voice` | JSONB | `{tone, personality, words_to_use[], words_to_avoid[], visual_style}` |
| `competitors` | JSONB | array |
| `marketing_goals` | JSONB | collected at onboarding (FLOW-02) |
| `business_hours` | JSONB | |
| `contact_info` | JSONB | `{email, phone, address}` |
| `logo_url` | VARCHAR(2048) | object-storage pointer (DB-15) |
| `is_complete` | BOOLEAN NOT NULL default false | onboarding completeness gate |

**organization_id enforcement:** unique FK (one profile/org) + org-scoped repo + `get_org_context` (satisfies 1-org-1-profile).

### 4.2 `ai_employees` (Backend Schema §7)
Employee identity + engine configuration (Maya = first config, D-04/D-AUTONOMY).

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | |
| `created_by_user_id` | INT NULL, FK SET NULL | |
| `name` | VARCHAR(120) NOT NULL | e.g. "Maya" |
| `employee_type` | VARCHAR(40) NOT NULL default `'MARKETING'` | CHECK `IN ('MARKETING')` now; growable — see O-P3-TYPES |
| `status` | VARCHAR(20) NOT NULL default `'DRAFT'` | CHECK `('DRAFT','ACTIVE','PAUSED','DISABLED','ARCHIVED')` |
| `autonomy_level` | INT NOT NULL default 2 | CHECK `(1,2,3)` — L1 assistant / L2 approval / L3 autonomous (D-AUTONOMY default L2) |
| `is_primary` | BOOLEAN NOT NULL default false | one primary employee (Maya) per org |
| `system_instructions` | TEXT | |
| `personality` | JSONB | |
| `working_hours` | JSONB | nullable (SET-08, P) |
| `configuration` | JSONB | engine/tool/agent config — future-proof (EMP-03) |

**organization_id enforcement:** FK + repo + partial unique index (§9).

### 4.3 `employee_skills` (Backend Schema §7)
Capabilities of an employee (map onto the 7 sub-agent skills later, AGENT-02).

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | |
| `employee_id` | INT NOT NULL, FK `ai_employees.id` **CASCADE** | |
| `skill_key` | VARCHAR(60) NOT NULL | e.g. `research`, `strategy`, `content`, `campaign`, `lead_crm`, `analytics` |
| `skill_name` | VARCHAR(120) | |
| `enabled` | BOOLEAN NOT NULL default true | |
| `config` | JSONB | runtime knobs |

**organization_id enforcement:** FK + repo + XOR with employee's org (composite FK, §17). UNIQUE (org, employee, skill_key).

### 4.4 `employee_tools` (Backend Schema §7; TOOL-03/04)
What tools exist, whether enabled, and their **risk level**.

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | |
| `employee_id` | INT NOT NULL, FK `ai_employees.id` CASCADE | |
| `tool_key` | VARCHAR(60) NOT NULL | e.g. `web_search`, `knowledge_retrieve`, `content_generate`, `publish`, `lead_create`, `analytics_read` |
| `tool_name` | VARCHAR(120) | |
| `enabled` | BOOLEAN NOT NULL default true | |
| `risk_level` | VARCHAR(20) NOT NULL | **CHECK `('LOW','MEDIUM','HIGH','CRITICAL')`** (TOOL-04) |
| `config` | JSONB | rate limits, allowlists, params |

**organization_id enforcement:** FK + repo + composite FK. UNIQUE (org, employee, tool_key). The risk_level CHECK + tool allowlist is the seeds of the Tool Registry (Phase 5) and approval gating (Phase 9).

### 4.5 `employee_permissions` (Backend Schema §7; EMP-02, AGENT-07)
Backend-owned policy: which employee actions require approval / are denied, with limits.

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | |
| `employee_id` | INT NOT NULL, FK `ai_employees.id` CASCADE | |
| `permission_key` | VARCHAR(120) NOT NULL | e.g. `content.publish`, `lead.create`, `budget.change`, `integration.connect` |
| `permission_type` | VARCHAR(20) NOT NULL default `'APPROVAL'` | **CHECK `('AUTO','APPROVAL','MANUAL','DENIED')`** |
| `enabled` | BOOLEAN NOT NULL default true | |
| `config` | JSONB | limits: max calls, cost ceiling, scopes |

**organization_id enforcement:** FK + repo + composite FK. UNIQUE (org, employee, permission_key). The LLM is never the authorization authority (EMP-02): these rows ARE the policy.

### 4.6 `goals` (Backend Schema §8; FLOW-02)
Business objectives. Anchor of the core loop (Goal → Plan → Tasks); tasks land in Phase 8.

| Column | Type | Notes |
|---|---|---|
| `organization_id` | INT NOT NULL, FK CASCADE | |
| `employee_id` | INT NULL, FK `ai_employees.id` CASCADE | nullable → org-level goal |
| `created_by_user_id` | INT NULL, FK SET NULL | |
| `title` | VARCHAR(255) NOT NULL | |
| `description` | TEXT | |
| `objective_type` | VARCHAR(80) NOT NULL | growable taxonomy (`leads`, `followers`, `engagement`, `revenue`, `tasks`) — no CHECK, service-validated (extensibility) |
| `target_value` | NUMERIC(14,2) NULL | |
| `current_value` | NUMERIC(14,2) NULL | progress |
| `unit` | VARCHAR(40) NULL | e.g. `leads`, `₹`, `posts` |
| `priority` | VARCHAR(20) NOT NULL default `'MEDIUM'` | CHECK `('LOW','MEDIUM','HIGH','URGENT')` |
| `status` | VARCHAR(20) NOT NULL default `'DRAFT'` | CHECK `('DRAFT','ACTIVE','PAUSED','COMPLETED','CANCELLED')` |
| `deadline` | TIMESTAMPTZ NULL | |
| `source` | VARCHAR(20) NOT NULL default `'MANUAL'` | CHECK `('MANUAL','AI','CHAT','IMPORTED')` |
| `milestones` | JSONB NULL | |

**organization_id enforcement:** FK + repo + composite FK. CHECK `target_value >= 0` when not null.

**Rationale for `goals` now (vs Phase 8):** onboarding collects business goals (FLOW-02) and goals are pure business data with a stable shape; tasks/steps/runs depend on the execution engine (Phase 5/8) and stay deferred. Flagged as open decision O-P3-GOALS (checklist lists `goals` under Phase 8).

---

## 5. Entity relationships (ER summary)

```
users ──< organization_members >── organizations
organizations ──< business_profiles (1:1, unique org_id)
organizations ──< ai_employees (1..N)
ai_employees ──< employee_skills
ai_employees ──< employee_tools
ai_employees ──< employee_permissions
ai_employees ──< goals
organizations ──< goals
(users) created_by ──< business_profiles / ai_employees / goals   (FK SET NULL)

Deferred to owning phases (identical org_id spine, same repo pattern):
tasks / task_steps / task_runs ──< ai_employees   (Phase 8)
conversations ──< ai_employees ──< messages       (Phase 7)
knowledge_sources ──< knowledge_documents ──< knowledge_chunks(pgvector) (Phase 6)
integrations ──< integration_accounts             (Phase 12)
campaigns ──< content_items ──< content_assets    (Phase 10/11)
crm_stages/leads ──< lead_activities              (Phase 13)
approvals ──< actions ──< action_results          (Phase 9)
analytics_events / campaign_metrics               (Phase 14)
ai_memories / ai_decisions                        (Phase 14)
notifications                                     (Phase 16)
subscriptions / usage_records                     (Phase 18)
```

Key arcs preserved for later phases: every child chain hangs off `organizations` (org_id), every executable unit hangs off `ai_employees`, `goals` bridges employees to the future task engine, `employee_types/tools/permissions` seed the Policy/Tool/Agent registries (Phase 5).

---

## 6. organization_id requirements & enforcement (per entity)

| Table | org_id column | FK CASCADE | Repo scoping | Composite FK | DB constraint |
|---|---|---|---|---|---|
| business_profiles | NOT NULL | ✓ | ✓ | — | UNIQUE(org_id) — 1 per org |
| ai_employees | NOT NULL | ✓ | ✓ | — | partial UNIQUE primary |
| employee_skills | NOT NULL | ✓ | ✓ | ✓ (org, employee_id) | |
| employee_tools | NOT NULL | ✓ | ✓ | ✓ | |
| employee_permissions | NOT NULL | ✓ | ✓ | ✓ | |
| goals | NOT NULL | ✓ | ✓ | ✓ (nullable employee side) | |

Enforcement is **layered** (defense in depth):
1. **Schema:** `organization_id NOT NULL` FK → `organizations.id ON DELETE CASCADE`, indexed (DB-03, Settings §14).
2. **Repository:** typed `BaseRepository` applies `model.organization_id == org_id` on every read/write (TR-01, §15).
3. **Request context:** `get_org_context` binds every request to one resolved org; unknown/non-member → 404 (D-AUTH).
4. **Composite FK** on child-of-employee tables so a child can never reference an employee of another tenant — **FK integrity across tenants is impossible**, not merely discouraged (§17).
5. **Tests:** cross-tenant denial suite (§19).

---

## 7. Primary keys

- All Phase 3 tables: `id INTEGER` autoincrement (matches Phase 2). Consistent, simple.
- **O-P3-BIGINT:** high-volume tables created in later phases (`analytics_events`, `messages`, `usage_records`, fut. `knowledge_chunks`) should use `BIGSERIAL`-style bigint. Migrating an INT PK post-data is painful, so decide before those tables land; Phase 3 tables stay INT for uniformity with the shipped identity tables.

---

## 8. Foreign keys & cascading behavior

| FK | On delete | Rationale |
|---|---|---|
| `organization_id → organizations.id` (all tenant tables) | **CASCADE** | Deleting a tenant wipes its data; org-level cleanup is the platform's delete path. |
| `employee_id → ai_employees.id` (skills/tools/permissions/goals) | **CASCADE** | Employee removal must not orphan policy rows. |
| `created_by_user_id → users.id` | **SET NULL** | Keep business data when a person's account is deleted (users are cross-tenant identities from Supabase). |
| `member.user_id → users.id`, `member.organization_id → organizations.id` (existing) | CASCADE | already shipped. |
| `audit_logs.organization_id/user_id` (existing) | **no FK** | audit history must survive parent deletion (append-only). |

Note: FK-only enforcement with plain `organization_id` still permits cross-tenant **reference integrity** bugs; §17 closes that with composite FKs on child rows.

---

## 9. Unique constraints (within-organization)

| Table | Constraint | Enforces |
|---|---|---|
| business_profiles | `UNIQUE(organization_id)` | one business profile per tenant |
| ai_employees | `UNIQUE(organization_id, name)` + **partial `UNIQUE(organization_id) WHERE is_primary`** | named uniqueness + exactly one primary employee (Maya) |
| employee_skills | `UNIQUE(organization_id, employee_id, skill_key)` | no duplicate capability |
| employee_tools | `UNIQUE(organization_id, employee_id, tool_key)` | no duplicate tool entry |
| employee_permissions | `UNIQUE(organization_id, employee_id, permission_key)` | one canonical policy row |
| goals | `UNIQUE` none (titles repeat) | — |

Global table uniqueness already exists on `users.email`, `users.auth_subject`, `organizations.slug` (Phase 2) — correct, since Supabase identity and slugs are platform-global. **Every new uniqueness is org-scoped**, not global, per Settings §14.

---

## 10. Check constraints

| Table | Check |
|---|---|
| organization_members (existing, hardening) | `role IN ('OWNER','ADMIN','MANAGER','MEMBER','VIEWER')` — add DB-level CHECK in Phase 3 foundation migration (currently service-validated only, DB-09) |
| ai_employees | `status IN (...)`; `autonomy_level IN (1,2,3)`; `employee_type IN ('MARKETING')` (growable, see O-P3-TYPES) |
| employee_tools | `risk_level IN ('LOW','MEDIUM','HIGH','CRITICAL')` (TOOL-04) |
| employee_permissions | `permission_type IN ('AUTO','APPROVAL','MANUAL','DENIED')` |
| goals | `priority IN (...)`; `status IN (...)`; `source IN (...)`; `target_value >= 0` when not null |

Portability: all `VARCHAR`-based checks — identical behavior under SQLite (tests) and PostgreSQL (prod/CI).

---

## 11. Indexes (Settings §15, DB-06)

All tenant tables: index on `organization_id` (FK index). Additional:

| Table | Index | Rationale |
|---|---|---|
| business_profiles | unique(org_id) | 1:1 lookup |
| ai_employees | `(organization_id, status)`; partial unique primary | employee lists by status; primary employee |
| employee_skills / tools / permissions | `(organization_id, employee_id)` unique composite (covers FK) | policy hydration per employee |
| goals | `(organization_id, status)`; `(organization_id, employee_id)`; `(organization_id, deadline)`; `(organization_id, priority)` | dashboard filters, planning horizon, backlog |
| audit_logs (existing) | add `(organization_id, created_at DESC)` if not added in Phase 2 | org-scoped audit browse |

Indexes are chosen to match the common queries (§16 API implications): Home/Employee/Tasks/Approvals dashboards are `org_id + status` scans.

---

## 12. Soft-delete requirements

- **Specs do not require soft delete** anywhere (Backend Schema, Settings, PRD, Master — none define `deleted_at`). Content uses explicit lifecycle states (`ANALYZED` terminal state), not soft delete.
- **Recommendation:** hard delete + audit trail (`audit_logs` records `resource_type`/`resource_id`/`event_type=*.deleted` before the row is removed). Simpler invariants; audit is the retention answer.
- **O-P3-SOFTDELETE open decision:** if product wants recoverability for content/campaigns later, introduce `deleted_at` on those tables in their owning phase — not Phase 3.

---

## 13. Audit requirements

- Reuse `app/modules/audit/service.py` `record_audit` (append-only). Extend `event_type` vocabulary: `business_profile.created/updated`, `ai_employee.{created,updated,status_changed}`, `employee_permissions.{created,updated}`, `goal.{created,updated,status_changed}`.
- Append-only invariant: no UPDATE/DELETE on `audit_logs`; DB-level `FOR UPDATE` lock not required, but service contract enforces "never modify".
- Every audit row: `organization_id`, `user_id`/`auth_subject` (actor), `event_type`, `outcome`, `resource_type`, `resource_id`, `ip_address`, `details` (JSON previous/new values where valuable), UTC `created_at` (DB-14, MCP Sec §20).
- No PII beyond actor identity; never log payloads or credentials (SEC-13).

---

## 14. PostgreSQL-specific considerations

- **pgvector:** enable `CREATE EXTENSION IF NOT EXISTS vector` in the Phase 3 infrastructure migration (DB-02). Consequence: **CI PostgreSQL service container must change from `postgres:16` to `pgvector/pgvector:pg16`** (the stock image lacks the extension). `knowledge_chunks` (embedding column `vector(...)`) stays in Phase 6; the extension is a harmless, idempotent foundation here.
- **JSONB:** all flexible-config columns use `JSON().with_variant(JSONB, "postgresql")` so SQLite test runs behave identically; production gets `jsonb` (queryable, GIN-capable later).
- **Numeric:** money/budgets/scores as `NUMERIC(14,2)`.
- **Timezone:** `timestamptz` everywhere + `business_profiles.timezone` for schedule rendering (TR-13).
- **Check/unique naming:** explicit constraint names (`chk_`, `uq_`, `ix_`) for stable downgrades and generated SQL in CI.
- **Partial index** for `ai_employees.is_primary` (`WHERE is_primary`) — PostgreSQL feature; SQLite tests accept it via `sqlalchemy` DDL? partial index DDL differs — must template the index with PG dialect in model (`postgresql_where`) so SQLite tests are unaffected. Flagged under tests.
- **Migration safety:** additive create-only; `downgrade` drops in reverse dependency order; verified `alembic upgrade head` + `alembic current` against PostgreSQL in CI before tests (already wired in `.github/workflows/ci.yml`).

---

## 15. Alembic migration order

One additive, backward-compatible foundation migration batch (new files, `down_revision = "a1b2c3d4e5f6"`), executed in CI before PostgreSQL tests:

```
M0  infra:  CREATE EXTENSION IF NOT EXISTS vector          (pgvector/pgvector:pg16 CI image)
M1  hardening:  CHECK constraint on organization_members.role  + audit_logs (org_id, created_at) index
M2  business_profiles
M3  ai_employees              (incl. partial unique index)
M4  employee_skills, employee_tools, employee_permissions  (composite FKs → ai_employees)
M5  goals                      (FK → ai_employees nullable)
```

- Strict dependency order M2→M5 (children reference parents); each is independent of the others.
- Verify: `alembic upgrade head` on fresh PostgreSQL; `alembic current` = latest; `alembic downgrade -1…base` round-trip test; offline `alembic upgrade head --sql` for review (all already part of CI flow).
- No data backfill; no column mutations on existing tables except the additive CHECK (M1).

---

## 16. Repository / query architecture

Extend `config/database.py` (`get_engine`, `get_session_factory`, `scope_query`) with a typed base repository that **guarantees tenant scoping**:

```
BaseRepository(model, db, org_id):
    get(id)         -> row where id AND organization_id == org_id  else None
    get_or_404(id)  -> get_tenant_or_404() (404, not 403 — D-AUTH, no enumeration)
    list(scopes…)   -> query always filtered by organization_id
    create(**data)  -> sets organization_id from org context; record_audit
    update(…)       -> re-scoped; record_audit
    delete(…)       -> scoped; record_audit(prior values)
TenantRepository auto-detects TenantMixin and refuses to run without org_id.
```

- Services (`app/modules/business/*`, `app/modules/employees/*`, `app/modules/goals/*` service.py) hold business rules; dependency `OrgScoped` provides `organization_id` + `role`; Pydantic schemas validate input; `require_role` gates mutations (MANAGER+ for business/employee edits; roles from DB only).
- The org never comes from the client — only the resolved `OrgContext`.
- This repository is the pattern every later phase's tables must use (TR-01).

---

## 17. Tenant-isolation strategy

Layered defense as in §6, plus one **hardening choice:**

- **Composite-FK integrity (recommended):** add `UNIQUE(organization_id, id)` on `ai_employees` (and on future parents like `tasks`), then children (`employee_skills`, `employee_tools`, `employee_permissions`, `goals.employee_id`) reference `(organization_id, employee_id)` via a composite FK. A child can then only ever point at an employee of the **same** organization — cross-tenant reference integrity becomes physically impossible, complementing service-level org scoping.
- Keep 404-on-unknown behavior (no tenant enumeration).
- Never trust `organization_id`/`role`/permissions from the frontend (D-AUTH).
- Test suite: org A attempts get/list/create/update/delete on org B rows → all denied (TST-02, TST-05).

---

## 18. API implications

Phase 3 is data foundation plus the business-data surface for Phase 2's "onboarding" gap. Routers registered under `settings.api_v1_prefix`:

- `GET/PATCH /v1/organizations/me` — org + business profile (org-driving from path, e.g. `/v1/orgs/{org_id}/...`) — **org_id in path, not header**; resolved by `get_org_context`.
- `PUT/PATCH /v1/orgs/{org_id}/business-profile` (MANAGER+) — `business_profiles`.
- `GET/POST /v1/orgs/{org_id}/employees`, `GET/PATCH /{employee_id}`, `POST/{id}/skills|tools|permissions` — `ai_employees` + policy tables (MANAGER+ for mutations; viewer read).
- `GET/POST /v1/orgs/{org_id}/goals`, `PATCH/{goal_id}`, status transitions.
- All mutations audit; all responses org-scoped; RBAC per §16.
- Feed the D-NAV surfaces (Home/Employee/Tasks) — these tables power Phase 3+ UI when the frontend phase lands.

---

## 19. Test strategy

- Reuse DB-agnostic conftest (SQLite default, `TEST_DATABASE_URL` PostgreSQL in CI with shared engine + truncate).
- **Schema/introspection:** `Base.metadata` maps to migration; every tenant model has non-null `organization_id` FK; constraint names exist.
- **Migration:** fresh upgrade head → `alembic current`; downgrade round-trip; offline SQL review; seed→upgrade path.
- **Constraint tests:** CHECK violations rejected (`autonomy_level=4`, `risk_level='WILD'`, `target_value=-1`, bad role); UNIQUE within org (duplicate skill_key) rejected; duplicate across orgs **allowed** (tenancy verified).
- **Tenant isolation:** cross-org read/write via API and repo both denied.
- **Repository:** `get_or_404` returns 404 for other-org rows; `list` never leaks.
- **Index smoke:** `EXPLAIN`/index existence on seeded PG in CI.
- **Partial index + JSONB variants** are PostgreSQL-only DDL — verify the models compile under SQLite without the `postgresql_where` leaking into test DDL (add a PG-only test marked to skip on SQLite).

---

## 20. Seed / development data strategy

- **No production seeding.** Migrations never insert business data in prod.
- **Dev/CI seed script** (`scripts/seed_dev.py`, idempotent, gate on `ENVIRONMENT=development`): demo org + Maya employee (primary, ACTIVE, L2) + default skill set (research/strategy/content/campaign/lead_crm/analytics) + conservative tool set with risk levels (web_search LOW, publish HIGH, budget_change CRITICAL) + default permission policy (publish→APPROVAL) + 3 sample goals.
- Test fixtures use factories (not the seed), seeded per-test inside the existing truncation lifecycle.

---

## 21. What belongs in Phase 3 (exact scope)

**IN-SCOPE (this phase):**
1. Infrastructure: pgvector extension enablement + CI service image → `pgvector/pgvector:pg16`.
2. Hardening: `organization_members.role` CHECK + audit browse index.
3. Tables: `business_profiles`, `ai_employees`, `employee_skills`, `employee_tools`, `employee_permissions`, `goals`.
4. Strengthened `TenantMixin` (FK + index) and new `BaseRepository` + `get_tenant_or_404` + composite-FK pattern.
5. Service layer + schemas + routers for the in-scope entities (business profile, employees + policy, goals).
6. Audit vocabulary for new entities.
7. Tests: schema/migration/constraint/tenant-isolation/repo; seed script.

**DEFERRED (each to its owning phase; same org_id spine + repo pattern reused):**
- `tasks`, `task_steps`, `task_runs` → Phase 8 (needs execution engine; checklist's own deliverable).
- `conversations`, `messages` → Phase 7.
- `knowledge_sources`, `knowledge_documents`, `knowledge_chunks` (embedding column) → Phase 6.
- `integrations`, `integration_accounts` (encrypted credentials) → Phase 12.
- `campaigns` → Phase 10, `content_items`, `content_assets` → Phase 11.
- `leads`, `lead_activities`, `crm_stages` → Phase 13.
- `approvals`, `actions`, `action_results` → Phase 9.
- `analytics_events`, `campaign_metrics` → Phase 14.
- `ai_memories`, `ai_decisions` → Phase 14.
- `notifications` → Phase 16.
- `subscriptions`, `usage_records` → Phase 18 (usage_records may be pulled forward to Phase 4 AI Gateway — open decision).

**Why this split (not the full DB-04 wave):** specs assign each family an owning phase; creating tables with no consuming code violates Master §25 phase gating, complicates later migrations, and bloats the foundation. The in-scope set is exactly what onboarding (business profile + employee) and the goals→plan loop need, plus the tenant/privacy infrastructure every later phase depends on.

---

## 22. Risks

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| P3-R1 | Cross-tenant access without composite-FK hardening | Low | Critical | §17 composite FKs + repo scoping + isolation tests + CI |
| P3-R2 | pgvector extension breaks CI (stock postgres image) | High | Medium | Switch CI to `pgvector/pgvector:pg16`; `IF NOT EXISTS` |
| P3-R3 | Partial index / JSONB variant leaks into SQLite test DDL | Medium | Medium | dialect-scoped index; PG-only marked tests |
| P3-R4 | Migration drift vs ORM (constraint names, ondelete) | Medium | Medium | `alembic upgrade head` + `current` + downgrade on fresh PG in CI |
| P3-R5 | Scope creep into full DB-04 wave | High (process) | Medium | Explicit IN/DEFERRED table (§21); O-P3-SCOPE confirmation |
| P3-R6 | `employee_type` CHECK too tight (future employees) | Medium | Low | Growable check via service-validation; keep CHECK minimal | 
| P3-R7 | INT vs BIGINT PK regret on high-volume tables | Medium | Low | O-P3-BIGINT decided before Phase 6/7/14 tables |

---

## 23. Open decisions (flag to user before implementation)

- **O-P3-SCOPE:** Confirm recommended business+foundation subset (this plan) vs full DB-04 canonical wave in Phase 3. *(Recommended: subset — matches specs' phase ownership and Master §25.)*
- **O-P3-GOALS:** `goals` table now (business data; recommended) vs checklist's Phase 8 placement.
- **O-P3-BIGINT:** Standardize future high-volume tables on BIGINT PKs from their creation phase (leave Phase 3 INT for uniformity).
- **O-P3-SOFTDELETE:** Confirm no soft-delete in Phase 3 (specs silent; hard delete + audit recommended).
- **O-P3-TYPES:** `employee_type` — keep DB CHECK minimal (`MARKETING` only) with service-level extensibility.
- **O-P3-COMPOSITE-FK:** Adopt composite-FK tenant enforcement now (recommended) vs repo-only despite slight schema complexity.
- **O-P3-USAGE:** Pull `usage_records` forward to Phase 4 (AI Gateway records usage/cost) — schedule its table creation accordingly (Phase 18 default).
- Prospective entries for `docs/DECISIONS.md` once resolved (D-P3-FOUNDATION, D-P3-SCOPE, D-P3-PGVECTOR).

---

## 24. Exit gate for Phase 3

- `alembic upgrade head` clean on fresh PostgreSQL (CI) + `alembic current` = latest; downgrade round-trip passes.
- All in-scope models map to schema; `organization_id` FK + enforcement verified by introspection tests.
- Tenant-isolation suite green (API + repo); constraint suite green (CHECK/UNIQUE); seed script idempotent.
- Backend pytest/ruff/mypy + CI PostgreSQL job green; frontend unaffected (no UI in this phase).
- No Phase 4 work started; Phase 2 unmodified.

*This document is a plan — nothing here has been committed. Awaiting confirmation of the open decisions, especially O-P3-SCOPE.*