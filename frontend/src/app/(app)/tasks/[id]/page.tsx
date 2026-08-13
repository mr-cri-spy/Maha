"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Ban, Play, RotateCcw } from "lucide-react";

import { ApprovalCard } from "@/design-system/components/approval-card";
import { Button } from "@/design-system/components/button";
import { TaskStatus } from "@/design-system/components/task-status";
import { WorkflowTimeline } from "@/design-system/components/workflow-timeline";
import { useAuth } from "@/lib/auth";
import {
  approveStep,
  cancelTask,
  getTask,
  getTaskRuns,
  getTaskTimeline,
  queueTask,
  rejectStep,
  retryTask,
  type Run,
  type Step,
  type TaskDetail,
  type TimelineEvent,
} from "@/lib/tasks";

const ACTIVE_STATUSES = new Set(["QUEUED", "RUNNING", "WAITING_APPROVAL"]);

function formatNumber(value: number): string {
  return new Intl.NumberFormat().format(value);
}

function StepRow({ step }: { step: Step }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-background p-3">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="text-muted">#{step.position}</span>
        <span className="font-mono text-xs">{step.action_type}</span>
        {step.approval_required ? (
          <span className="text-xs text-warning" title="Controlled action — human decision required">
            controlled
          </span>
        ) : null}
      </div>
      <div className="flex items-center gap-3">
        {step.error_code ? <span className="text-xs text-danger">{step.error_code}</span> : null}
        <TaskStatus
          status={step.status}
          label={step.execution_deferred && step.status === "APPROVED" ? "Approved (Phase 9)" : undefined}
        />
      </div>
    </li>
  );
}

function RunSummary({ run }: { run: Run }) {
  return (
    <section className="rounded-lg border border-border bg-elevated p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-card-title font-semibold">Latest run</h2>
        <TaskStatus status={run.status} />
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-muted">Attempt</dt>
          <dd className="font-medium">#{run.run_number}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Tokens</dt>
          <dd className="font-medium">{formatNumber(run.total_tokens)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Latency</dt>
          <dd className="font-medium">{run.latency_ms} ms</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Estimated cost</dt>
          <dd className="font-medium">${run.estimated_cost_usd}</dd>
        </div>
      </dl>
      {run.provider && run.model ? (
        <p className="mt-3 text-xs text-muted">
          {run.provider} · {run.model}
          {run.error_code ? ` · ${run.error_code}` : ""}
        </p>
      ) : null}
    </section>
  );
}

export default function TaskDetailPage() {
  const params = useParams<{ id: string }>();
  const taskId = Number(params.id);
  const { token, activeOrganizationId, organizations } = useAuth();

  const [task, setTask] = React.useState<TaskDetail | null>(null);
  const [timeline, setTimeline] = React.useState<TimelineEvent[]>([]);
  const [runs, setRuns] = React.useState<Run[]>([]);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  const orgId = activeOrganizationId;
  const role = organizations.find((m) => m.organization.id === orgId)?.role;
  const canManage = role === "OWNER" || role === "ADMIN" || role === "MANAGER";

  const load = React.useCallback(
    async (org: number, tkn: string) => {
      const [detail, events, history] = await Promise.all([
        getTask(org, tkn, taskId),
        getTaskTimeline(org, tkn, taskId),
        getTaskRuns(org, tkn, taskId),
      ]);
      setTask(detail);
      setTimeline(events);
      setRuns(history);
      return detail;
    },
    [taskId],
  );

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (orgId === null || !token) return;
      setLoadError(null);
      try {
        await load(orgId, token);
      } catch (err) {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : "Failed to load task");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, token, load]);

  React.useEffect(() => {
    if (orgId === null || !token || task === null) return;
    if (!ACTIVE_STATUSES.has(task.status)) return;
    const id = window.setInterval(() => {
      void load(orgId, token).catch(() => undefined);
    }, 3_000);
    return () => window.clearInterval(id);
  }, [orgId, token, task, load]);

  const runAction = async (action: () => Promise<unknown>) => {
    if (orgId === null || !token) return;
    setBusy(true);
    setLoadError(null);
    try {
      await action();
      await load(orgId, token);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  if (orgId === null || !token) {
    return <p className="p-6 text-body text-muted">Loading…</p>;
  }

  if (task === null) {
    return <p className="p-6 text-body text-danger">{loadError ?? "Loading…"}</p>;
  }

  const pendingApprovalStep =
    task.steps.find((step) => step.approval_required && step.approval_decision === null) ?? null;
  const isDeferred = task.status === "DEFERRED";

  return (
    <div className="flex flex-1 flex-col gap-5 p-6">
      <header className="flex flex-col gap-2">
        <Link
          href="/tasks"
          className="inline-flex items-center gap-1 text-xs text-secondary hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to tasks
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-section font-semibold tracking-tight">{task.title}</h1>
          <TaskStatus status={task.status} />
        </div>
        <p className="text-xs text-muted">
          Task #{task.position} · {task.task_type} · priority {task.priority}
          {task.plan_id !== null ? ` · plan #${task.plan_id}` : ""}
        </p>
        {task.description ? <p className="max-w-2xl text-body text-secondary">{task.description}</p> : null}
        {loadError ? <p className="text-sm text-danger">{loadError}</p> : null}
      </header>

      {pendingApprovalStep !== null ? (
        <ApprovalCard
          step={pendingApprovalStep}
          pending={busy}
          canManage={canManage}
          onApprove={() => void runAction(() => approveStep(orgId, token, taskId))}
          onReject={() => void runAction(() => rejectStep(orgId, token, taskId))}
        />
      ) : null}

      {isDeferred ? (
        <p className="rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm text-secondary">
          <strong className="font-medium text-warning">Side effect pending.</strong> Approved steps
          are recorded but execution ships in Phase 9 — this task is DEFERRED, never marked
          complete.
        </p>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        {task.status === "PLANNED" ? (
          <Button size="sm" onClick={() => void runAction(() => queueTask(orgId, token, taskId))} disabled={busy}>
            <Play className="h-4 w-4" aria-hidden />
            Queue
          </Button>
        ) : null}
        {ACTIVE_STATUSES.has(task.status) ? (
          <Button
            size="sm"
            variant="outline"
            onClick={() => void runAction(() => cancelTask(orgId, token, taskId))}
            disabled={busy || !canManage}
          >
            <Ban className="h-4 w-4" aria-hidden />
            Cancel
          </Button>
        ) : null}
        {task.status === "FAILED" || task.status === "CANCELLED" ? (
          <Button
            size="sm"
            variant="outline"
            onClick={() => void runAction(() => retryTask(orgId, token, taskId))}
            disabled={busy || !canManage}
          >
            <RotateCcw className="h-4 w-4" aria-hidden />
            Retry
          </Button>
        ) : null}
        {task.status === "QUEUED" || task.status === "RUNNING" ? (
          <p className="text-xs text-muted">Polling live progress…</p>
        ) : null}
      </div>

      <section className="flex flex-col gap-3">
        <h2 className="text-card-title font-semibold">Steps</h2>
        <ul className="flex flex-col gap-2">
          {task.steps.map((step) => (
            <StepRow key={step.id} step={step} />
          ))}
        </ul>
      </section>

      {task.latest_run !== null ? <RunSummary run={task.latest_run} /> : null}

      {runs.length > 1 ? (
        <section className="flex flex-col gap-3">
          <h2 className="text-card-title font-semibold">Run history</h2>
          <ul className="flex flex-col gap-2">
            {runs.map((run) => (
              <li
                key={run.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-background p-3 text-sm"
              >
                <span className="text-muted">Attempt #{run.run_number}</span>
                <span className="text-xs text-muted">
                  {run.total_tokens} tokens · {run.latency_ms} ms · ${run.estimated_cost_usd}
                </span>
                <TaskStatus status={run.status} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="flex flex-col gap-3">
        <h2 className="text-card-title font-semibold">Timeline</h2>
        <WorkflowTimeline events={timeline} />
      </section>
    </div>
  );
}