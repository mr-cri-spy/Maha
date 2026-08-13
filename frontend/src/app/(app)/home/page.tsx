"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Plus } from "lucide-react";

import { Button } from "@/design-system/components/button";
import { TaskStatus } from "@/design-system/components/task-status";
import { useAuth } from "@/lib/auth";
import { createGoal, listGoals, type Goal } from "@/lib/tasks";

const OBJECTIVE_TYPES = ["GROWTH", "SALES", "MARKETING", "OPERATIONS", "CUSTOM"] as const;

export default function HomePage() {
  const { profile, organizations, activeOrganizationId, token } = useAuth();
  const active = organizations.find((m) => m.organization.id === activeOrganizationId);

  const [goals, setGoals] = React.useState<Goal[]>([]);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [title, setTitle] = React.useState("");
  const [objectiveType, setObjectiveType] = React.useState<string>("GROWTH");
  const [creating, setCreating] = React.useState(false);

  const orgId = activeOrganizationId;
  const role = active?.role;
  const canManage = role === "OWNER" || role === "ADMIN" || role === "MANAGER";

  const refresh = React.useCallback(async () => {
    if (orgId === null || !token) return;
    try {
      setGoals(await listGoals(orgId, token));
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load goals");
    }
  }, [orgId, token]);

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (orgId === null || !token) return;
      try {
        const result = await listGoals(orgId, token);
        if (!cancelled) {
          setGoals(result);
          setLoadError(null);
        }
      } catch (err) {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : "Failed to load goals");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, token]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (orgId === null || !token || title.trim() === "") return;
    setCreating(true);
    setLoadError(null);
    try {
      await createGoal(orgId, token, {
        title: title.trim(),
        objective_type: objectiveType,
      });
      setTitle("");
      await refresh();
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to create goal");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="flex flex-1 flex-col gap-6 p-6">
      <header>
        <h1 className="text-section font-semibold tracking-tight">
          {active ? active.organization.name : "Welcome"}
        </h1>
        <p className="mt-1 text-body text-secondary">
          Signed in as {profile?.email}
          {active ? ` · role: ${active.role}` : ""}
        </p>
      </header>

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="text-card-title font-semibold">Goals</h2>
          <span className="text-xs text-muted">{goals.length} total</span>
        </div>

        {canManage ? (
          <form
            className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-elevated p-3"
            onSubmit={handleCreate}
          >
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="What should your AI employee achieve?"
              required
              className="h-9 min-w-0 flex-1 rounded-md border border-border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            <select
              value={objectiveType}
              onChange={(event) => setObjectiveType(event.target.value)}
              className="h-9 rounded-md border border-border bg-background px-2 text-sm outline-none"
            >
              {OBJECTIVE_TYPES.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
            <Button size="sm" type="submit" disabled={creating || title.trim() === ""}>
              <Plus className="h-4 w-4" aria-hidden />
              Add goal
            </Button>
          </form>
        ) : null}

        {loadError ? <p className="text-sm text-danger">{loadError}</p> : null}

        {goals.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-6 text-center text-body text-muted">
            No goals yet. Create a goal and generate a plan for it.
          </p>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2">
            {goals.map((goal) => (
              <li key={goal.id}>
                <Link
                  href={`/goals/${goal.id}`}
                  className="flex flex-col gap-2 rounded-lg border border-border bg-elevated p-4 transition-colors hover:border-accent/50"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate font-medium">{goal.title}</p>
                      <p className="mt-0.5 text-xs text-muted">
                        {goal.objective_type} · {goal.priority}
                      </p>
                    </div>
                    <TaskStatus status={goal.status} />
                  </div>
                  <span className="inline-flex items-center gap-1 text-xs text-accent-secondary">
                    Generate &amp; review plan <ArrowRight className="h-3 w-3" aria-hidden />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}