/**
 * Typed client for the Phase 5 Task Engine APIs (§9/§10).
 *
 * Mirrors the backend response shapes in `app/modules/tasks/schemas.py` and
 * `app/modules/goals/schemas.py`. Everything is org-scoped in the URL path;
 * auth is injected per call from the current session token.
 */

import { api } from "@/lib/api";

export interface Goal {
  id: number;
  organization_id: number;
  employee_id: number | null;
  title: string;
  description: string | null;
  objective_type: string;
  priority: string;
  status: string;
  source: string;
  created_at: string;
}

export interface Plan {
  id: number;
  organization_id: number;
  created_by_user_id: number | null;
  goal_id: number | null;
  employee_id: number | null;
  title: string;
  status: string;
  summary: string | null;
  plan_json: PlanJson | null;
  version: number;
  generation_status: string;
  generation_error: { code?: string; message?: string } | null;
  generated_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PlanJson {
  title?: string;
  summary?: string | null;
  tasks?: PlanJsonTask[];
}

export interface PlanJsonTask {
  position: number;
  title: string;
  description?: string | null;
  task_type?: string;
  priority?: string;
  depends_on?: number[];
  steps?: PlanJsonStep[];
}

export interface PlanJsonStep {
  position: number;
  action_type: string;
  input?: Record<string, unknown>;
}

export interface Task {
  id: number;
  organization_id: number;
  goal_id: number | null;
  plan_id: number | null;
  employee_id: number | null;
  title: string;
  description: string | null;
  task_type: string;
  priority: string;
  status: string;
  depends_on: Array<number | { id: number; title: string }> | null;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface Step {
  id: number;
  organization_id: number;
  task_id: number;
  position: number;
  action_type: string;
  input_json: Record<string, unknown>;
  status: string;
  result_json: Record<string, unknown> | null;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
  approval_required: boolean;
  approval_requested_at: string | null;
  approval_decision: string | null;
  approved_by_user_id: number | null;
  approval_decided_at: string | null;
  execution_deferred: boolean;
}

export interface Run {
  id: number;
  organization_id: number;
  task_id: number;
  run_number: number;
  status: string;
  trigger: string;
  provider: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  latency_ms: number;
  estimated_cost_usd: string;
  request_id: string | null;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
  claimed_at: string | null;
  claimed_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface TaskDetail extends Task {
  steps: Step[];
  latest_run: Run | null;
}

export interface TimelineEvent {
  event_type: string;
  resource_type: string | null;
  resource_id: string | null;
  user_id: number | null;
  outcome: string;
  details: string | null;
  created_at: string;
}

export interface GenerateResult {
  plan_id: number;
  generation_status: string;
}

export interface StartResult {
  run_ids: number[];
}

export interface QueueResult {
  run_id: number;
}

function orgPath(organizationId: number, path: string): string {
  return `/organizations/${organizationId}${path}`;
}

export async function listGoals(organizationId: number, token: string): Promise<Goal[]> {
  return api<Goal[]>(orgPath(organizationId, "/goals"), { token });
}

export async function createGoal(
  organizationId: number,
  token: string,
  values: { title: string; objective_type: string; description?: string },
): Promise<Goal> {
  return api<Goal>(orgPath(organizationId, "/goals"), {
    method: "POST",
    token,
    body: values,
  });
}

export async function generatePlan(
  organizationId: number,
  token: string,
  goalId: number,
): Promise<GenerateResult> {
  return api<GenerateResult>(orgPath(organizationId, `/goals/${goalId}/plans/generate`), {
    method: "POST",
    token,
  });
}

export async function getPlan(organizationId: number, token: string, planId: number): Promise<Plan> {
  return api<Plan>(orgPath(organizationId, `/plans/${planId}`), { token });
}

export async function listPlans(
  organizationId: number,
  token: string,
  filters: { goalId?: number; status?: string } = {},
): Promise<Plan[]> {
  const params = new URLSearchParams();
  if (filters.goalId !== undefined) params.set("goal_id", String(filters.goalId));
  if (filters.status !== undefined) params.set("status", String(filters.status));
  const qs = params.toString();
  return api<Plan[]>(orgPath(organizationId, `/plans${qs ? `?${qs}` : ""}`), { token });
}

export async function approvePlan(
  organizationId: number,
  token: string,
  planId: number,
): Promise<Plan> {
  return api<Plan>(orgPath(organizationId, `/plans/${planId}/approve`), {
    method: "POST",
    token,
  });
}

export async function rejectPlan(
  organizationId: number,
  token: string,
  planId: number,
): Promise<Plan> {
  return api<Plan>(orgPath(organizationId, `/plans/${planId}/reject`), {
    method: "POST",
    token,
  });
}

export async function startPlan(
  organizationId: number,
  token: string,
  planId: number,
): Promise<StartResult> {
  return api<StartResult>(orgPath(organizationId, `/plans/${planId}/start`), {
    method: "POST",
    token,
  });
}

export async function listTasks(
  organizationId: number,
  token: string,
  filters: { goalId?: number; planId?: number; status?: string } = {},
): Promise<Task[]> {
  const params = new URLSearchParams();
  if (filters.goalId !== undefined) params.set("goal_id", String(filters.goalId));
  if (filters.planId !== undefined) params.set("plan_id", String(filters.planId));
  if (filters.status !== undefined) params.set("status", String(filters.status));
  const qs = params.toString();
  return api<Task[]>(orgPath(organizationId, `/tasks${qs ? `?${qs}` : ""}`), { token });
}

export async function getTask(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<TaskDetail> {
  return api<TaskDetail>(orgPath(organizationId, `/tasks/${taskId}`), { token });
}

export async function getTaskTimeline(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<TimelineEvent[]> {
  return api<TimelineEvent[]>(orgPath(organizationId, `/tasks/${taskId}/timeline`), { token });
}

export async function getTaskRuns(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<Run[]> {
  return api<Run[]>(orgPath(organizationId, `/tasks/${taskId}/runs`), { token });
}

export async function queueTask(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<QueueResult> {
  return api<QueueResult>(orgPath(organizationId, `/tasks/${taskId}/queue`), {
    method: "POST",
    token,
  });
}

export async function cancelTask(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<void> {
  await api<void>(orgPath(organizationId, `/tasks/${taskId}/cancel`), {
    method: "POST",
    token,
  });
}

export async function retryTask(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<QueueResult> {
  return api<QueueResult>(orgPath(organizationId, `/tasks/${taskId}/retry`), {
    method: "POST",
    token,
  });
}

export async function approveStep(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<void> {
  await api<void>(orgPath(organizationId, `/tasks/${taskId}/approve`), {
    method: "POST",
    token,
  });
}

export async function rejectStep(
  organizationId: number,
  token: string,
  taskId: number,
): Promise<void> {
  await api<void>(orgPath(organizationId, `/tasks/${taskId}/reject`), {
    method: "POST",
    token,
  });
}
