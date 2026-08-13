# PHASE 5 — Task, Planning & Controlled Execution Foundation

**Status:** Plan (awaiting review/approval) · **Checkpoint base:** `ba43e0d` (`phase-4-ai-employee`) · **Date:** 2026-08-13

**Sources read:** `MAHA_Master_Prompt_OpenCode.pdf`, `docs/00_MASTER_SPEC.md`, `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md`, `docs/PHASE_3_DATABASE_PLAN.md`, `docs/PHASE_4_AI_EMPLOYEE_PLAN.md`, `docs/DECISIONS.md`, and the 11 product PDFs extracted from `maha.zip` (App Flow, Backend Schema, Content Guidelines, Implementation Plan, Installation & Plugins, MCP Security, PRD, Settings/Database/Deployment, Sub-Agent Architecture, Tech Stack, UI/UX).

**Live code inspected:** `app/modules/goals/*`, `app/modules/employees/*`, `app/modules/ai/*` (runtime, policy, limits, usage, context, config_service, employee_config, router, schemas), `app/modules/auth/deps.py`, `app/db/base_repository.py`, `app/modules/audit/{events,service}.py`, `app/models/{base,constants,goal,employee,identity,usage}.py`, `config/{settings,database}.py`, `alembic/env.py`, `alembic/versions/*`, `tests/conftest.py`, `pyproject.toml`, `frontend/src/{app,components,design-system,lib}`.

---

## 1. Architecture

Phase 5 adds one engine plane — the **Task Engine** (EMP-01) — as a reusable core, plus the **Planner** (the first AI Employee Engine sub-engine that produces model-generated artifacts). It does NOT add the Orchestrator, Agent Registry, Tool Registry, Execution Engine (external side effects), Approval Engine, or Memory. Those stay in their owning phases (see §20, §21).

```
Browser (Next.js) ── api.mashnu.com (FastAPI modular monolith)
    │
    ├─ tasks module (NEW: app/modules/tasks/*)
    │     PlansService · TasksService · StepsService · RunsService
    │     StateMachine (authoritative, service-only) · ExecutionGate
    ├─ ai module (EXTENDED)
    │     ai/planner.py (NEW) — PlannerAgent: Goal → structured plan
    │     AIEmployeeRuntime.generate() — reused unchanged as the ONLY
    │        provider entry point for ai_generate steps (runtime.py)
    ├─ audit module (EXTENDED — new event vocabulary, same record_audit)
    └─ queue (EXTEND the existing ROOT workers/: register Phase 5 jobs into the
          single workers/celery_app.py "maha" app — NO second Celery app)
          Celery workers = EXECUTORS, never decision-makers.
          Re-validate policy/state/budget in-DB before acting.
    │
    ▼
PostgreSQL (new: plans, tasks, task_steps, task_runs) · Redis (broker/locks)
```

**Productization note (feature-productization skill):** the task engine is **reusable core** (Workflow/Automation-Template + AI-Agent primitive); Maya/Marketing remains a **configuration** on top. The plan-approval + task-status surfaces map to a reusable Dashboard/Component; the CRUD/queue APIs map to the API/SDK surface. No client-specific logic lives in the engine.

**Module organization (BE-03):** new `app/modules/tasks/` (plans + tasks + steps + runs — one cohesive task engine, matching EMP-01 "Task Engine"); the checklist module list has `tasks` but not `plans`, so plan logic lives under `tasks/` rather than creating an unlisted module. AI concerns (planner prompt + structured parse) live in `app/modules/ai/planner.py`; the task engine never talks to a provider directly — it always goes through `AIEmployeeRuntime`.

---

## 2. Runtime flow (Goal → Plan → Controlled Execution)

The product loop (00_MASTER_SPEC §3; FLOW-04) mapped to Phase 5 execution:

```
1. Goal submitted / already ACTIVE            (goals table — Phase 3, unchanged)
2. USER ACTION (gate #1): POST /goals/{id}/plans/generate (MANAGER+)
        → creates a DRAFT plan SHELL (plan_json empty, generation_status=PENDING)
        → enqueues planner job; returns plan_id + generation_status (§9)
3. PlannerAgent (worker): POPULATES the existing DRAFT shell — context
        (ContextBuilder) → MODEL → validated structured plan → persisted
        (generation_status=COMPLETED). On failure the shell REMAINS with
        generation_status=FAILED + generation_error (§15). No plan-state change.
4. USER ACTION (gate #2): POST /plans/{id}/approve (MANAGER+) — only when the
        shell is populated → plan APPROVED; tasks materialized (PLANNED) from
        plan.tasks JSON (repeat approve is a 409 no-op)
5. USER ACTION (gate #3): POST /tasks/{id}/queue or POST /plans/{id}/start
        (MANAGER+) → a task_run row is created FIRST (status=QUEUED,
        run_number=1 or n+1) → job enqueued with run_id + task_id
6. Worker claims the EXACT run (atomic task_runs QUEUED→RUNNING by run_id; §14),
        walks steps in order:
        - ai_generate step → policy/limits preflight → AIEmployeeRuntime.generate()
          → usage recorded → result_json on step
        - controlled_action step → gate #4 holds: WAITING_APPROVAL
7. USER ACTION (gate #4): POST /tasks/{id}/approve|reject (MANAGER+; placeholder)
        → approve: step → APPROVED (deferred, NEVER COMPLETED) and the task either
          resumes remaining ai_generate steps or holds DEFERRED (§4) while the side
          effect awaits Phase 9
        → reject: step → FAILED (APPROVAL_REJECTED), task → FAILED
8. Terminal for Phase 5: COMPLETED / FAILED / CANCELLED / DEFERRED; each attempt
        is a distinct task_run id (tokens, latency, cost); every transition is
        audited + observable (§17).
```

**Invariant held end-to-end (D-READ-ONLY-GEN, EMP-02):** `MODEL → CONTEXT → POLICY → APPROVAL → EXECUTION`. The model *proposes*; the backend *decides*. No model-generated plan or step auto-executes: each of the four gates above requires an authenticated human action or a worker re-validation that re-checks policy and state in-DB.

---

## 3. Goal → Plan → Task relationships

```
goals (Phase 3, unchanged)
  │ 1─N
  ▼
plans  (goal_id FK nullable; Phase 5 binds to a goal)     ← model-generated artifact
  │ 1─N  (plan.tasks JSON → materialized rows on approval)
  ▼
tasks  (goal_id FK nullable, plan_id FK nullable, employee_id nullable)
  │ 1─N
  ▼
task_steps  (task_id composite FK; ordered by position)
  │ 1─N
  ▼
task_runs   (task_id FK; one row per execution attempt)
```

- A **goal** is the business objective (existing Phase 3 entity, `app/models/goal.py`).
- A **plan** is the structured artifact the Planner produces for one goal: ordered tasks with priority, dependencies, and steps. It is persisted, versioned, and must be approved before any task row is created.
- A **task** is a unit of work materialized from an approved plan (or later, Phase 7/8, directly from chat). Tasks hang off `goals` and optionally off a specific `ai_employee` via the same composite-FK pattern as goals (`fk_tasks_org_employee`, mirroring `fk_goals_org_employee`).
- A **task_step** is an executable unit with a validated structured input and an action type.
- A **task_run** is one execution attempt (retryable), recording model/tokens/latency/status/cost per Backend Schema §9 / DB-10.
- **Ownership:** `organization_id` on every row (TenantMixin). `created_by_user_id` on plans/tasks. `employee_id` optional and tenant-locked by composite FK. A task never changes org; `TenantRepository` forces `organization_id` from request context (D-AUTH).
- **Goal interactions:** cancelling a goal cascades CANCELLED to its non-terminal tasks (service-level, audited). Completing a goal leaves tasks untouched. Goal status CHECKs stay as-is (Phase 3).
- **Dependency scope (Phase 5 vs Phase 8):** Phase 5 provides ONLY the minimum `depends_on` representation the planner/task foundation needs — a JSONB list of task ids *within the same org*, validated by the service for same-org membership, no self-reference, bounded length (≤ 50), and acyclicity, used for deterministic ordering when a plan "start" queues its tasks. Phase 5 does **not** implement the Phase 8 dependency engine (dynamic dependency resolution, wait/blocked scheduling semantics, re-scheduling on dependency completion, dependency-driven monitoring).

---

## 4. Task state machine (canonical, spec-grounded)

Source of truth = **Impl Plan §8** (via 00_MASTER_SPEC): *Planned, Pending, Running, Waiting Approval, Executing, Completed, Failed, Cancelled*. The checklist Phase 8 repeats this list verbatim. States below are the canonical Phase 5 set; every deviation is justified.

### 4.1 TASK_STATUSES

| Canonical | Spec synonym | Why it exists / trigger |
|---|---|---|
| `PLANNED` | "Planned" | Task born from an approved plan. Known, sequenced, **not** released. Trigger: plan approval materializes tasks. |
| `QUEUED` | "Pending" | Released to the worker queue. Trigger: `POST /tasks/{id}/queue` or plan "start" (user action) — or a rejected→retry re-queue. |
| `RUNNING` | "Running" + "Executing" | A worker is executing steps. **Collapsed**: spec lists both Running and Executing as the same observable claim (a task is either being run or not); a separate "Executing" adds a redundant transient with no transition semantics. Trigger: worker claim (atomic conditional UPDATE). |
| `WAITING_APPROVAL` | "Waiting Approval" | A `controlled_action` step is at the execution gate. The task is durable and resumable. Trigger: worker reaches a gated step. |
| `DEFERRED` | *(none — deliberate Phase 5 deviation, see below)* | At least one `controlled_action` step was APPROVED but its external side effect is NOT executed in Phase 5 (deferred to the Phase 9 Execution Engine). The task is **non-terminal**: it must NEVER reach COMPLETED while a deferred step is pending. Trigger: an approval leaves no further executable steps. Phase 9 resumes this task. |
| `COMPLETED` | "Completed" | All steps terminal-success. Trigger: worker finishes. |
| `FAILED` | "Failed" | Unrecoverable error (step failure, budget, validation, rejected approval). Trigger: worker or reconciliation sweep. |
| `CANCELLED` | "Cancelled" | Human stopped it (or goal cascade). Terminal. Trigger: `POST /tasks/{id}/cancel` (MANAGER+). |

**Why `DEFERRED`:** the spec's task vocabulary (Planned, Pending, Running, Waiting Approval, Executing, Completed, Failed, Cancelled) assumes the Approval Engine and Execution Engine are co-present — an approved action executes immediately and the task continues. Phase 5 deliberately defers side-effecting execution to Phase 9 (SEC-10 independence; no tool/MCP execution). Deferring the action requires a holding state so the system never represents a deferred external side effect as COMPLETED. `DEFERRED` is terminal within Phase 5's authority and is resumed by Phase 9.

**Excluded by decision (documented):**
- `DRAFT` (task): not in the spec's task list. Task rows are born from approved plans only, so there is no pre-plan task authoring state. The *plan* carries `DRAFT` instead.
- `PAUSED`: not in the spec's task list. A manual hold has no owning requirement until Phase 8 (scheduling / working-hours on the employee). A RUNNING task can be CANCELLED at a step boundary instead. Revisit in Phase 8.

### 4.2 TASK_STEP_STATUSES

`PENDING → RUNNING → WAITING_APPROVAL → APPROVED`, plus `COMPLETED` for executed steps and terminal `FAILED`, `SKIPPED`, `CANCELLED`. A `controlled_action` step has an explicit split: the human decision (`WAITING_APPROVAL → APPROVED`) is SEPARATE from execution (never performed in Phase 5).
- `APPROVED` is the **human decision** recorded on the gated step (`approval_decision`, `approved_by_user_id`, `approval_decided_at`, `execution_deferred=true`). It is NOT COMPLETED — the side effect is *deferred to Phase 9* and never executed by Phase 5 (no tool/MCP execution; SEC-10: approval independent of model output).
- `COMPLETED` is reserved for frictionless step outcomes: `ai_generate` steps that succeeded or (in later phases) actions actually executed by the Phase 9 engine. A step whose side effect is deferred NEVER reaches COMPLETED (UI shows "Approved — awaiting execution in Phase 9").
- `SKIPPED`: step not reached because a prior step failed/cancelled or a dependency short-circuited.

### 4.3 TASK_RUN_STATUSES

`QUEUED → RUNNING → COMPLETED | FAILED | CANCELLED`. Runs are execution attempts; they have no PLANNED/WAITING_APPROVAL (a run pauses with its task). A run has no DEFERRED state of its own: when its task defers, the run has already terminated and the DEFERRED status lives on the task.

### 4.4 PLAN_STATUSES

`DRAFT → APPROVED | REJECTED`, plus `SUPERSEDED` when a newer plan is generated for the same goal (one live plan per goal — unique partial index). The plan is the first gate; `APPROVED` never happens without a human.

### 4.5 Transition matrix (who/what triggers)

| From | To | Trigger | Actor |
|---|---|---|---|
| PLANNED | QUEUED | queue/start action | MANAGER+ (or plan start) |
| QUEUED | RUNNING | worker claim (CAS) | worker |
| QUEUED | CANCELLED | cancel | MANAGER+ / goal-cancel cascade |
| QUEUED | FAILED | claim-time validation failure (inactive employee, policy, budget) | worker |
| RUNNING | WAITING_APPROVAL | worker hits gated step | worker |
| RUNNING | COMPLETED | all steps terminal | worker |
| RUNNING | FAILED | step error / budget mid-run / lease expiry | worker / sweep |
| RUNNING | CANCELLED | cancel at step boundary | MANAGER+ |
| WAITING_APPROVAL | RUNNING | step approved, worker resumes remaining executable steps | worker (after human approve) |
| WAITING_APPROVAL | DEFERRED | step approved and no further executable steps remain | worker (after human approve) |
| RUNNING | DEFERRED | all remaining steps are approved-deferred | worker |
| WAITING_APPROVAL | CANCELLED | cancel while waiting | MANAGER+ |
| WAITING_APPROVAL | FAILED | step rejected | worker (after human reject) |
| DEFERRED | — | Phase 9 resumes and eventually completes the action | Phase 9 (out of Phase 5 authority) |
| FAILED | QUEUED | retry (new run) | MANAGER+ |
| CANCELLED | QUEUED | retry (new run, remaining steps) | MANAGER+ |
| COMPLETED | — | terminal | — |

All transitions go through the service `StateMachine` (single authority); HTTP endpoints never set `status` directly. **Completion guard:** COMPLETED is reached only when every step is COMPLETED or SKIPPED and none are in APPROVED (deferred) — a deferred side effect can never be represented as COMPLETED.

---

## 5. Execution gate

The gate is the concrete embodiment of `MODEL → CONTEXT → POLICY → APPROVAL → EXECUTION`. Four distinct gates:

- **Gate 1 — Plan generation (context → model):** a model plan is produced and persisted `DRAFT`. Generation requires an ACTIVE employee + valid config + within budget (reuses `AIEmployeeRuntime`/`LimitsEngine` preflight semantics for the planner call itself, metered into `usage_records` like any `ai.generate`).
- **Gate 2 — Plan approval (approval before task materialization):** `POST /plans/{id}/approve` (MANAGER+) flips `DRAFT→APPROVED` and materializes tasks in `PLANNED`. A model-generated plan **never** auto-approves and never auto-runs.
- **Gate 3 — Queue (approval before execution):** `POST /tasks/queue` or `/plans/{id}/start` (MANAGER+) releases tasks to the queue. Nothing executes without this explicit human release.
- **Gate 4 — Step execution (policy + approval before side effects):** the worker re-validates, per step, inside the DB transaction before doing anything:
  1. task still belongs to the org and is in `RUNNING` (CAS claim);
  2. employee still `ACTIVE` and policy still allows the operation (`PolicyComputer.decide`);
  3. budget preflight still passes (`LimitsEngine.preflight` — atomic, org + employee ceilings);
  4. `action_type` boundary: `ai_generate` → AUTO; `controlled_action` → `WAITING_APPROVAL`, never auto-executed. An approval obtained here unlocks ONLY the gate — it never runs the action; `controlled_action` steps hold the task at `DEFERRED` once no executable steps remain (§4).

**What Phase 5 can execute (exact):** only `ai_generate` steps — read-only model calls through `AIEmployeeRuntime.generate()`. **What Phase 5 never executes:** any external side effect (publish, send, pay, mutate external systems, MCP/tool calls), and an approved-deferred step never becomes COMPLETED. `controlled_action` steps stop at the approval placeholder and their execution is explicitly deferred to Phase 9.

---

## 6. Policy & approval interaction

- **Policy (backend-owned, EMP-02):** `employee_skills/employee_tools/employee_permissions` (Phase 4 registries) remain the only source of capability truth. `PolicyComputer` is extended with `decide_step(action_type, tool_key?)` so the worker can answer "is this step permitted, and how is it gated?" — returning `AUTO | APPROVAL | DENIED`:
  - `ai_generate`: AUTO for an ACTIVE employee (extends D-READ-ONLY-GEN from generation to generation-shaped tasks); DENIED if a HIGH/CRITICAL tool policy is present and material to the step.
  - `controlled_action` in Phase 5: always APPROVAL-gated (placeholder), never AUTO, never DENIED-by-execution (it has no execution).
- **Approval placeholder (explicit boundary):** the full Approval Engine (`approvals`, `actions`, `action_results`, Approve/Edit/Reject/expiration, G-07 expiry) is **Phase 9**. Phase 5 only needs a decision point at the gate, so the decision is recorded on the gated **task_step** row (`approval_required`, `approval_requested_at`, `approval_decision`, `approved_by_user_id`, `approval_decided_at`) + audit events. Approver = any MANAGER+ (OWNER/ADMIN for nothing extra in Phase 5). The AI can never self-approve: the decision endpoint requires an authenticated human; the worker only reads the recorded decision (SEC-10). Approval grants the gate, not execution: after APPROVED the step is deferred and the task holds `DEFERRED` unless further `ai_generate` steps remain (§4).
- **Approval boundary matrix:**

| Risk (TOOL-04) | Example | Phase 5 behaviour |
|---|---|---|
| LOW | read-only generation | AUTO (gate 4) |
| MEDIUM | create content / schedule | approval-gated placeholder (full engine Phase 9) |
| HIGH/CRITICAL | publish, send, change budget | approval-gated placeholder (execution deferred) |

---

## 7. Database changes (Phase 5 tables only)

PK strategy stays **Integer** (`IntPkMixin`) matching Phases 1–4. Every tenant-owned row carries `organization_id` with `ondelete=CASCADE` (Settings §14; TR-01). All controlled values get DB CHECK constraints driven by `app/models/constants.py` (existing convention).

**New tables (Phase 5 — this phase):**

1. `plans`
   - org-scoped; `goal_id` FK→goals (nullable, but Phase 5 requires a goal), `employee_id` nullable w/ composite FK to `ai_employees` (pattern of `fk_goals_org_employee`), `created_by_user_id`.
   - `title`, `status` (CHECK: DRAFT/APPROVED/REJECTED/SUPERSEDED), `summary`, `plan_json` (JSONB: ordered task list with priorities/dependencies/steps — the validated planner output), `version`, and generation-progress columns `generation_status` (PENDING/GENERATING/COMPLETED/FAILED — **job progress, NOT a lifecycle state**), `generation_error` (JSONB), `generated_at`. The lifecycle stays DRAFT until a human approves; generation success/failure never changes `status` (§5, §15).
   - Indexes: `(organization_id, status)`, `(organization_id, goal_id)`. Unique partial index: one non-terminal plan per goal (`WHERE status NOT IN ('REJECTED','SUPERSEDED')`).
   - Deviation flag: `plans` is **not** in DB-04's core-table list (spec lists only `goals, tasks, task_steps, task_runs`). It is an additive artifact required for the plan gate; see §22 (D-PH5-PLANS).

2. `tasks`
   - org-scoped; `goal_id` nullable FK→goals, `plan_id` nullable FK→plans, `employee_id` nullable w/ composite FK, `created_by_user_id`.
   - `title`, `description`, `task_type` (CHECK, Phase 5: `GENERATION`, `ACTION`), `priority` (reuse LOW/MEDIUM/HIGH/URGENT), `status` (TASK_STATUSES CHECK), `depends_on` (JSONB list of task ids, org-validated, acyclicity checked in service), `due_date` nullable.
   - Indexes: `(organization_id, status)`, `(organization_id, goal_id)`, `(organization_id, plan_id)`, `(organization_id, employee_id)`.

3. `task_steps`
   - org-scoped; `task_id` via composite FK `(organization_id, task_id) → tasks(organization_id, id)` (child-lock pattern, mirroring policy rows).
   - `position` (int), `action_type` (CHECK: `ai_generate`, `controlled_action`), `input_json` (JSONB, Pydantic-validated structured input), `status` (TASK_STEP_STATUSES CHECK), `result_json` (JSONB), `error_code`, `started_at`, `finished_at`.
   - Approval columns (placeholder): `approval_required` (bool), `approval_requested_at`, `approval_decision` (CHECK: NULL/APPROVED/REJECTED), `approved_by_user_id`, `approval_decided_at`, `execution_deferred` (bool; Phase 5 sets true on APPROVED — the side effect is not executed).
   - Unique `(organization_id, task_id, position)`. Index `(organization_id, task_id)`.

4. `task_runs`
   - org-scoped; `task_id` composite FK; `run_number` (int, per-task attempt counter); `status` (TASK_RUN_STATUSES CHECK); `trigger` (`MANUAL`, `RETRY`, `PLAN_START`); `provider`, `model`; `input_tokens`, `output_tokens`, `total_tokens`, `latency_ms`, `estimated_cost_usd` (Numeric(14,8)); `request_id`; `error_code`; `started_at`, `finished_at`; `claimed_at`/`claimed_by` (worker lease).
   - **Execution identity:** each run row is created BEFORE enqueueing and its `id` IS the execution identity handed to Celery (`run_id`, alongside `task_id`, `organization_id`, `run_number`). The worker CAS-claims the exact run by `run_id`. `run_number` is the per-task attempt counter; unique `(organization_id, task_id, run_number)` is the DB backstop forbidding a second row for the same attempt (DB-10; TR-08).
   - Indexes: `(organization_id, task_id)`, `(organization_id, status)`.

**Deliberately NOT created in Phase 5 (stay in owning phases per D-01/PHASE_3_DATABASE_PLAN):**
`agents`, `agent_*` (Phase 10) · `approvals`, `actions`, `action_results` (Phase 9) · `conversations`, `messages` (Phase 7) · `knowledge_*` (Phase 6) · `integrations`, `integration_accounts` (Phase 12) · `campaigns`, `content_*` (Phase 11) · `leads`, `lead_activities`, `crm_stages` (Phase 13) · `analytics_events`, `campaign_metrics` (Phase 14) · `ai_memories`, `ai_decisions` (Phase 14) · `notifications` (Phase 16) · `subscriptions` (Phase 18).

**No changes to existing tables.** `goals` (Phase 3) stays untouched; tasks reference it. `employee_permissions` etc. stay as the policy source.

---

## 8. Celery & queue architecture

**Current state:** Celery is already wired at the repo ROOT (`workers/celery_app.py`, `workers/tasks.py`, `workers/__init__.py`): one `maha` Celery app with the broker/result backend from settings, `include=["workers.tasks"]`, and hard limits `task_time_limit=600`, `task_soft_time_limit=540`, `task_default_retry_delay=30`, `task_max_retries=2`. Phase 5 **EXTENDS** this infrastructure — exactly ONE Celery app; a second `backend/workers` is NOT created.

**File changes (extend, not duplicate):**
- MODIFY `workers/celery_app.py` — append the Phase 5 task module to `include=[...]`; add a `beat_schedule` entry for the reconciliation sweep.
- MODIFY `workers/tasks.py` — catalogue the two new jobs (`plans.generate`, `tasks.run`) alongside the existing placeholder import.
- ADD `workers/plans_tasks.py` — job bodies that call the task-engine services (registered via `include`, or `shared_task`; no worker-facing HTTP).
- ADD `app/modules/tasks/*` — the service/engine/state-machine layer the jobs and API both call.

- **Queues:** one default queue `maha` in Phase 5. Job types: `plans.generate` and `tasks.run`. Routing is by task name; no per-tenant queues in MVP (documented; revisit for noisy-neighbor isolation post-MVP).
- **Executor, not decider (the hard rule):** workers never make authorization decisions. Every job carries `(organization_id, employee_id, task_id, run_id, requested_by_user_id)` and **re-validates in-DB** before acting: tenant-scoped row lookups, correct current state (run-level CAS claim), employee ACTIVE, `PolicyComputer` step decision, `LimitsEngine.preflight`. No HTTP re-auth; no trust of the enqueue payload beyond ids.
- **Claiming (run-level):** atomic `UPDATE task_runs SET status='RUNNING', claimed_at=now() WHERE id=:run_id AND organization_id=:org AND task_id=:task AND status='QUEUED'`; rowcount=1 wins (see §14). Duplicate delivery for the same `run_id` resolves to the SAME run.
- **Retries/backoff:** reuse the existing global `task_max_retries=2` / `task_default_retry_delay=30` (per-job override allowed). Exhausted retries → task FAILED with `error_code`. Distinct from provider-level `max_retries` in `AIEmployeeConfig`.
- **Beat:** add the reconciliation sweep to the existing app (stale-run detection, §15). Phase 5 ships only the sweep (no scheduling/calendar — Phase 8).
- **Testing:** `task_always_eager=True` in tests so jobs run inline without a broker (matches conftest's no-Redis-on-dev posture).

---

## 9. API surface

All endpoints org-scoped under `/organizations/{organization_id}`, same RBAC ladder as Phase 3/4 (`ViewerScoped`/`ManagerScoped` from `auth/deps.py`). Reads VIEWER+; gate actions MANAGER+.

| Method | Path | Role | Action |
|---|---|---|---|
| POST | `/goals/{goal_id}/plans/generate` | MANAGER+ | Create DRAFT plan shell (generation_status=PENDING) + enqueue planner job; returns plan_id + generation_status (§5, §15). |
| GET | `/plans` | VIEWER+ | List plans (filter `goal_id`, `status`). |
| GET | `/plans/{plan_id}` | VIEWER+ | Plan detail + task preview + generation_status/error (poll here while generating). |
| POST | `/plans/{plan_id}/approve` | MANAGER+ | **Gate 2** — plan→APPROVED (only when populated), materialize PLANNED tasks (repeat → 409). |
| POST | `/plans/{plan_id}/reject` | MANAGER+ | Plan→REJECTED (audited; regenerate allowed). |
| POST | `/plans/{plan_id}/start` | MANAGER+ | **Gate 3** — create a QUEUED task_run per PLANNED task (dependency-ordered), enqueue; returns run ids. |
| GET | `/tasks` | VIEWER+ | List (filter `goal_id`, `employee_id`, `status`, `plan_id`). |
| GET | `/tasks/{task_id}` | VIEWER+ | Task + steps + latest run. |
| GET | `/tasks/{task_id}/timeline` | VIEWER+ | Task timeline (audit/event feed, §17). |
| GET | `/tasks/{task_id}/runs` | VIEWER+ | Run history incl. tokens/latency/cost. |
| POST | `/tasks/{task_id}/queue` | MANAGER+ | **Gate 3** (single) — create QUEUED task_run then enqueue; returns run id. |
| POST | `/tasks/{task_id}/cancel` | MANAGER+ | Cooperative cancel (§14). |
| POST | `/tasks/{task_id}/retry` | MANAGER+ | New run (run_number+1) for FAILED/CANCELLED; enqueues with the new run_id (idempotent). |
| POST | `/tasks/{task_id}/approve` | MANAGER+ | Placeholder approval → step APPROVED (deferred); task resumes or → DEFERRED. |
| POST | `/tasks/{task_id}/reject` | MANAGER+ | Placeholder rejection → step FAILED (APPROVAL_REJECTED), task → FAILED. |

No worker-facing HTTP endpoints — workers act through the services/engine directly. No SSE (Phase 7). Progress is polled; every transition is audit + timeline.

---

## 10. Frontend UX (minimum, AI Employee feel)

Per D-NAV, `tasks` is already a top-level nav item; `approvals` exists for Phase 9. Phase 5 adds:

- **Plan Preview (goal submission + gate 2):** on a goal detail screen, "Generate plan" → polls `GET /plans/{id}` while `generation_status` is PENDING/GENERATING (truthful operational state: "Planning…", per UIUX-14); on FAILED shows the generation error + Regenerate action; on COMPLETED shows the plan preview card list: tasks with priority/dependencies/steps + summary, with **Approve plan / Reject** actions (MANAGER+). This is the model-plan-never-auto-runs UX.
- **Tasks list (`/tasks`):** filterable by status (including `DEFERRED`); `TaskCard` grid; each card shows `TaskStatus` (color + text + icon, never color alone — UIUX-14) and priority.
- **Task detail (`/tasks/[id]`):** `WorkflowTimeline` (UIUX-22) of audit events; step list with per-step status (including "Approved — awaiting execution Phase 9"); latest `task_run` (tokens/latency/cost); actions Queue / Cancel / Retry; live progress via polling (`/timeline`).
- **Approval placeholder:** an `ApprovalCard`-style inline panel on a WAITING_APPROVAL task showing what the step is, why it was gated, and Approve / Reject (placeholder only; full Approval Center is Phase 9). A DEFERRED task shows a truthful "side effect pending Phase 9 execution" state — never COMPLETED.
- **Design system:** only reuse/extend what exists (`design-system/components`, tokens): add `task-card`, `task-status`, `workflow-timeline`, `plan-preview` components; dark-first tokens unchanged. No generic dashboard, no chat (Phase 7).

---

## 11. Security model (Phase 5 attack-surface matrix)

| Threat | Phase 5 mitigation |
|---|---|
| IDOR (guess task/plan id) | Every read/write through `TenantRepository`; org filter applied structurally; 404 on cross-tenant (never 403). |
| Cross-tenant access | `organization_id` FK + composite FKs on children; no client-supplied org; worker re-queries tenant-scoped. |
| Ownership manipulation | `created_by_user_id` set from context; `organization_id` forced by repo (never from input); tasks can't move orgs. |
| Impersonation | Identity from Supabase token only (D-AUTH); role from DB; no header/body identity. |
| Unauthorized queue/cancel/retry/approve | All gate endpoints MANAGER+; state transitions only via `StateMachine`. |
| Approval bypass | Decision only via authenticated endpoint; worker reads recorded decision; AI can't self-approve (SEC-10); step gate is backend-enforced, not model-echoed. |
| Replay (re-run a cancelled/failed job) | Each attempt is ONE task_run row (its `id` is the worker identity) created before enqueue; duplicate delivery re-attaches to the same run_id via CAS; retry creates run_number+1. |
| Duplicate execution | At-least-once + a single run row per attempt (unique `(task_id, run_number)` backstop) + run-level CAS claim (TR-08). |
| Prompt-injection action requests | Planner output is structured JSON validated by Pydantic; `action_type` constrained to the two known types; external content never overrides policy (SEC-07; MCP Sec §7/§19). |
| Malicious parameters | Pydantic bounds on inputs (`input_json`); budgets/limits never client-controlled; steps validated before execution. |
| Privilege escalation | RBAC on every endpoint; worker has no HTTP surface; no privilege assumptions in jobs. |
| Budget bypass / denial-of-wallet | `LimitsEngine` atomic ledger reused for planner + every `ai_generate` step (org + employee ceilings); task depth/retry/token caps (§16). |

---

## 12. Tenant isolation

Same guarantees as Phases 3–4, now covering the new tables:
- DB: `organization_id` on `plans/tasks/task_steps/task_runs` with CASCADE; composite FKs prevent attaching a step to another org's task; partial unique index on plans is per-org.
- Repository: all reads/writes via `TenantRepository` (org filter always applied; §`_org_filter`).
- Worker: jobs are enqueued with org/task ids but re-validate membership/state in-DB before touching anything; the queue payload is never treated as authorization.
- API: `OrgContext` resolves membership from DB; unknown org = 404 (no tenant enumeration, D-AUTH).
- Tests: dedicated cross-tenant suite (task/plan/run access from another org must 404; worker claim of another org's task must no-op).

---

## 13. Idempotency

| Operation | Key / mechanism |
|---|---|
| Plan generation | POST creates a DRAFT shell, fenced by the one-live-plan-per-goal partial unique index. A repeat/duplicate generation for the same goal does not create a second plan row — the prior plan is superseded (`SUPERSEDED`) and then a new shell may be created. |
| Plan approve | Conditional transition DRAFT→APPROVED; repeat approve is a 409 with current state. |
| Task materialization | Single transaction during plan approve; unique `(plan_id, position)` prevents duplicate task rows on retry of approve. |
| Task queue/start | A QUEUED task_run exists per attempt; re-queueing a PLANNED task makes run 1; a second run row for the same run_number is blocked by the unique constraint. |
| Task run execution | The run row is created BEFORE enqueueing and its id IS the idempotency key; duplicate delivery CAS-claims the same run_id; unique `(task_id, run_number)` also forbids a second row for an attempt. |
| Retry endpoint | `retry` creates a NEW task_run with run_number+1 (only from FAILED/CANCELLED) then enqueues with the new run_id; repeated calls while a run is QUEUED/RUNNING are no-ops. |
| Approve/reject | Conditional update on `approval_decision`; a second decision is rejected (409) — one decider per step. |
| Goal-cancel cascade | `UPDATE ... WHERE status IN ('PLANNED','QUEUED','RUNNING','WAITING_APPROVAL','DEFERRED')` — idempotent set-cancel. |

---

## 14. Concurrency

- **Budget races:** no new mechanism — `LimitsEngine` atomic conditional UPDATE (org + employee ledgers) is reused per planner call and per `ai_generate` step (already serialized by row lock + WHERE re-check; review decision 1).
- **Duplicate worker claim (run-level):** CAS `UPDATE task_runs SET status='RUNNING', claimed_at=now() WHERE id=:run_id AND organization_id=:org AND task_id=:task AND status='QUEUED'` (rowcount=1 wins); a duplicate delivery for the same run_id sees RUNNING and no-ops — it resolves to the SAME run, never a duplicate.
- **Concurrent cancellation:** cancel = conditional `UPDATE ... WHERE status IN ('QUEUED','RUNNING','WAITING_APPROVAL')`. Cooperative: the worker checks current state at each step boundary; a mid-step cancellation lets the current step finish, then the task ends CANCELLED.
- **Concurrent updates of task fields:** optimistic — transition updates carry a status precondition (or `version` column) so stale writers fail.
- **Concurrent approvals:** single decider enforced by conditional update on `approval_decision` (first write wins, 409 otherwise).
- **Concurrent task replay** (worker double-delivery): run row + lease is the idempotency anchor (§13); second delivery re-attaches to the existing run.
- **Worker crash:** lease (see §15).

---

## 15. Failure & recovery

- **Provider failure:** an `ai_generate` step that fails records usage `status='failed'` (existing UsageRecorder semantics) and a step `error_code`; job retries with backoff; exhaustion → task FAILED.
- **Worker crash (stale RUNNING):** each RUNNING run holds a lease (`claimed_at` + soft-time-limit margin); a Celery-beat reconciliation sweep fails runs whose lease has lapsed → task FAILED with `RUN_STALE`, audited `task_run.reconciled`. The next retry starts a fresh run.
- **Budget mid-run:** Phase 5 has no mid-flight budget stop (all gates pre-flight; status `budget` stays reserved, review decision 2). A long task crossing UTC midnight settles each step against `usage_records`; next-day ceiling reads committed spend — acceptable, documented.
- **Planner failure (single deterministic strategy):** the DRAFT shell is created BEFORE enqueueing. If the planner succeeds it populates the shell (generation_status=COMPLETED). If it fails (or the worker crashes mid-generation), the shell REMAINS with `generation_status=FAILED` and `generation_error` metadata (code + message, JSONB); `GET /plans/{plan_id}` surfaces it. The user then REGENERATES explicitly via POST /plans/generate. The plan lifecycle `status` stays DRAFT throughout — generation success or failure never changes the plan state (§5).
- **Approval rejection:** step REJECTED → task FAILED (`APPROVAL_REJECTED`); retry requires re-planning (re-generate/re-approve) — a rejected step is never silently re-run.
- **Reconciliation of enqueue:** jobs enqueued but never claimed (worker down) remain QUEUED; a sweep can requeue after a lease timeout (Phase 5: surfaced as QUEUED status; auto-requeue added with the sweep).

---

## 16. Usage & cost controls

- **Metering:** every provider call (planner + each `ai_generate` step) goes through `AIEmployeeRuntime.generate()`, which ALWAYS records a `usage_records` row (ok/failed; budget-gate denials audited, never metered — review decision 2). `task_runs` aggregates step totals (tokens, latency, cost) per attempt; `task_runs.estimated_cost_usd` is the task-attempt ledger.
- **Hard ceilings (reused):** org daily budget (25.0 default) + per-employee daily budget via `LimitsEngine` atomic reservation. A task cannot over-spend the org even across many steps.
- **Per-run caps (extend `AIEmployeeConfig` semantics):** step run-token cap = `max_tokens_per_run`; step count per task ≤ configurable `max_steps_per_task` (default 50, D-PH5-DEPTH); task depth = 1 (no sub-task recursion — no uncontrolled loops, SEC-11); job retries ≤ 2 (existing global `task_max_retries`, overridable per job); step timeout = `timeout_seconds`; `max_tool_calls_per_run` reserved for Phase 9.
- **Denial-of-wallet:** no recursive spawning, no unbounded retries, bounded plan size (task list capped, e.g., ≤ 50 tasks/plan).

---

## 17. Audit events & observability (new vocabulary in `audit/events.py`)

```
plan.created            plan.updated            plan.approved
plan.rejected           plan.superseded         plan.failed
task.created            task.updated            task.status_changed
task.queued             task.started            task.completed
task.failed             task.cancelled          task.retried
task_step.started       task_step.completed     task_step.failed
task_step.skipped       task_step.cancelled
task_step.approval_requested   task_step.approved   task_step.rejected
task_run.started        task_run.completed      task_run.failed
task_run.reconciled
```

Every event carries `organization_id`, `resource_type`, `resource_id` (task/plan/run id), actor (`user_id`/`auth_subject` for human actions; `user_id=None` for worker-initiated transitions with `details={"actor":"worker"}`), and `details` (from/to status, error_code, run_number/run_id, step position). Written through the existing `record_audit` (append-only).

**Observability (merged here):**
- Structured logging binds `organization_id`, `employee_id`, `task_id`, `run_id`, `step_position` on every worker and service log line (ANA-07).
- The `/tasks/{task_id}/timeline` endpoint exposes the audit-derived timeline to the UI (truthful operational states — UIUX-08).
- Per-attempt telemetry: `task_runs` (tokens, latency, cost) + `usage_records` per step = full cost trace; `request_id` links a provider call to its run.
- Reuse Sentry + existing logger conventions; add counters for task failures, approval rates, stale-run reconciliations (ANA-05).

---

## 18. Testing strategy

New files `tests/test_phase5_{plans,tasks,state_machine,gate,idempotency,concurrency,security,tenant_isolation,migrations,workers,api}.py`, following the conftest pattern (SQLite in-memory default, optional `TEST_DATABASE_URL` PostgreSQL; Celery `task_always_eager`). Coverage:

- **State machine:** full transition table (legal + illegal transitions), goal-cancel cascade.
- **Gate:** plan never auto-approves; tasks never auto-queue; `ai_generate` AUTO only when policy/budget/employee pass; `controlled_action` always WAITING_APPROVAL.
- **Idempotency:** duplicate enqueue, duplicate job delivery (at-least-once), duplicate approve/reject, duplicate plan generate → supersede.
- **Concurrency:** two workers claim one task (one wins), concurrent cancel vs running step, concurrent approval (one decider), budget race reuse (already covered by Phase 4 suite, extend for step-level).
- **Tenant isolation / security:** cross-org task/plan/run access → 404; worker claim of another org → no-op; approval bypass attempts; injection-shaped planner output rejected.
- **Workers:** eager execution of `plans.generate`/`tasks.run` jobs, lease expiry → reconcile → FAILED.
- **Migrations:** offline `alembic upgrade head --sql` clean; downgrade drops only Phase 5 tables.
- **API:** endpoint contract + RBAC matrix (VIEWER reads, MANAGER gates).
- **Frontend:** component tests for `task-status`, `workflow-timeline`, plan-preview approve/reject flow.

Standard gates (unchanged): `./scripts/check-backend.sh` (ruff → mypy → pytest → offline alembic SQL) and `./scripts/check-frontend.sh`.

---

## 19. Migration sequence

1. Single additive migration `b50000000001_task_execution_foundation` **after** `b40000000002_ai_budgets` (current head), creating `plans`, `tasks`, `task_steps`, `task_runs` with all CHECKs/indexes/partial-unique constraints above.
2. Register the new models in `app/models/__init__.py` (so `alembic/env.py` `target_metadata` sees them) and extend `app/models/constants.py` with `PLAN_STATUSES`, `TASK_STATUSES`, `TASK_STEP_STATUSES`, `TASK_RUN_STATUSES`, `TASK_TYPES`, `ACTION_TYPES`, `EXECUTION_GATES`.
3. Downgrade drops only the four Phase 5 tables (fully reversible; no data migration).
4. Backward-compatible by construction: no existing table is altered; `goals` and Phase 4 tables are untouched.

---

## 20. MVP scope (Phase 5 in-scope)

1. `plans` / `tasks` / `task_steps` / `task_runs` tables + models + migration.
2. PlannerAgent (`ai/planner.py`) producing validated structured plans (goal → DRAFT plan shell → populated → approved).
3. Canonical state machine incl. `DEFERRED` (§4) + `StateMachine` service (single authority).
4. Execution gate (§5) + step-level policy/approval placeholder (§6).
5. Extend the existing root `workers/` app: register `plans.generate` / `tasks.run` jobs, run-level CAS claim (`run_id` identity), lease + reconcile sweep (§8, §15).
6. Task Engine API (§9) + RBAC.
7. Minimal frontend UX: plan preview + tasks list/detail/timeline/status + approval placeholder (§10).
8. Idempotency, concurrency, cost controls, audit vocabulary + observability (§13, §14, §16, §17).
9. Test suite (§18).

## 21. Deferred scope (explicitly NOT in Phase 5)

- **Phase 6:** knowledge engine, pgvector retrieval, crawl/embed.
- **Phase 7:** chat, SSE streaming, tool-calling-from-chat, conversations/messages.
- **Phase 8:** full task management breadth — scheduling/calendar, the full dependency engine (wait/block scheduling semantics, dynamic resolution, dependency-driven monitoring), history/logs UI breadth, task creation from chat; Phase 5 only lays the foundation tables/state/gate/minimum dependency ordering.
- **Phase 9:** approval engine (`approvals`, `actions`, `action_results`), Approve/Edit/Reject/expiration, Approval Center, execution of `controlled_action` side effects.
- **Phase 10:** sub-agents / agent registry / agent tables.
- **Phase 12/18:** integrations, MCP gateway, tool execution (no external side effects in Phase 5).
- **Phase 14:** memory, analytics dashboards, AI insights.
- **Future:** billing/subscriptions, notifications, AI workforce types.

**Boundary rule:** Phase 5 never performs an external side effect and never materializes Phase 8/9 tables. If a feature needs real execution, it waits for its owning phase.

## 22. Open decisions & recommendations

| ID | Decision | Recommendation |
|---|---|---|
| D-PH5-PLANS | Persist plans as a table (additive beyond DB-04) vs JSONB on goals | **Table** — first-class plan gate, versioning, audit (planning is a Phase 5 deliverable). |
| D-PH5-GATE-APPROVED | Approved-but-unexecuted `controlled_action` step outcome | **Step → APPROVED (deferred); task → DEFERRED** (non-terminal holding state) when no executable steps remain. Never COMPLETED while deferred; Phase 9 resumes and completes. |
| D-PH5-STATES | Exclude `PAUSED` / task `DRAFT`; add `DEFERRED` | **Exclude PAUSED/DRAFT** (not in spec); **include DEFERRED** as a justified Phase 5 deviation (holding state for deferred side effects). Revisit PAUSED with scheduling (Phase 8). |
| D-PH5-QUEUE | Single queue vs per-tenant; beat sweep | **Single `maha` queue + beat reconcile sweep** for MVP. |
| D-PH5-APPROVAL | Placeholder on task_steps vs minimal `approval_requests` table | **Placeholder on task_steps**; Phase 9 owns approval tables. |
| D-PH5-PLAN-SYNC | Planner job synchronous vs async | **RESOLVED (this revision): async shell design** — POST creates a DRAFT shell (PENDING) + enqueues; worker populates; GET polls. Generation success/failure never changes the plan lifecycle state. |
| D-PH5-DEPS | `depends_on` JSONB vs dependency table | **JSONB + service validation** (same-org, no self-reference, bounds, acyclicity) for deterministic plan-start ordering only. Phase 8 owns the full dependency engine (wait/block scheduling, dynamic resolution). |
| D-PH5-DEPTH | Step/task caps defaults (G-06) | **50 steps/task, 50 tasks/plan, 2 job retries (existing `task_max_retries`), 1-level depth.** |
| D-PH5-REQUEUE | Auto-requeue of abandoned QUEUED jobs | **Reconcile sweep marks stale RUNNING→FAILED; QUEUED surfaced, manual re-queue** in Phase 5. |
| D-PH5-PLANS-GOAL | Plan must bind to a goal | **Yes (goal-bound only)** in Phase 5; planless/chat planning arrives with Phase 7. |

## 23. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Scope bleed into Phase 8/9 (scheduling, approvals engine, real execution) | Hard boundary rule (§21); controlled_action never executes; approval is placeholder-only. |
| State-machine drift vs spec | `StateMachine` is the single authority; constants + CHECKs; transition table (incl. DEFERRED) tested exhaustively. |
| Worker duplicate execution (at-least-once) | One task_run row per attempt = the idempotency key; run-level CAS claim + lease; unique `(task_id, run_number)` backstop (TR-08). |
| Budget double-count across steps/planner | Every call flows through the single `LimitsEngine`/`UsageRecorder` path; run ledger is additive. |
| Model-produced plans that are malformed/overreaching | Pydantic-validated structured output; `action_type` allowlist; plan/task caps; never auto-execute (gates 2–4). |
| Approval placeholder confusion (product trust) | UI states it plainly ("execution deferred to Phase 9"); truthful operational states only (UIUX-08). |
| Long task crossing UTC midnight vs daily budget | Each step settles individually against `usage_records`; ceiling re-read per step (documented). |
| Reconcile sweep racing a live worker | Lease + status precondition on reconcile UPDATE; only lapsed leases are failed. |
| Plan table deviating from DB-04 | Recorded as D-PH5-PLANS; additive only; reversible. |
