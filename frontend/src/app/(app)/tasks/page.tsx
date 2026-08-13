"use client";

import * as React from "react";

import { TaskCard } from "@/design-system/components/task-card";
import { useAuth } from "@/lib/auth";
import { listTasks, type Task } from "@/lib/tasks";

const STATUS_OPTIONS = [
  "ALL",
  "PLANNED",
  "QUEUED",
  "RUNNING",
  "WAITING_APPROVAL",
  "DEFERRED",
  "COMPLETED",
  "FAILED",
  "CANCELLED",
] as const;

export default function TasksPage() {
  const { token, activeOrganizationId } = useAuth();
  const [status, setStatus] = React.useState<string>("ALL");
  const [tasks, setTasks] = React.useState<Task[]>([]);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const orgId = activeOrganizationId;

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (orgId === null || !token) return;
      setLoadError(null);
      try {
        const result = await listTasks(orgId, token, {
          status: status === "ALL" ? undefined : status,
        });
        if (!cancelled) setTasks(result);
      } catch (err) {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : "Failed to load tasks");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, token, status]);

  return (
    <div className="flex flex-1 flex-col gap-5 p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-section font-semibold tracking-tight">Tasks</h1>
          <p className="mt-1 text-body text-secondary">
            Tasks your AI employee works from. Approved plans only run after you start them.
          </p>
        </div>
        <label className="flex items-center gap-2 text-xs text-muted">
          Status
          <select
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground outline-none"
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option === "ALL" ? "All" : option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
      </header>

      {loadError ? <p className="text-sm text-danger">{loadError}</p> : null}

      {tasks.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-10 text-center text-body text-muted">
          No tasks here yet. Generate and approve a plan to create tasks.
        </p>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {tasks.map((task) => (
            <li key={task.id}>
              <TaskCard task={task} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}