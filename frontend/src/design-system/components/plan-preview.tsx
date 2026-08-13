import { Button } from "@/design-system/components/button";
import type { Plan } from "@/lib/tasks";
import { cn } from "@/lib/utils";

const PRIORITY_TONE: Record<string, string> = {
  HIGH: "bg-danger/10 text-danger",
  CRITICAL: "bg-danger/10 text-danger",
  MEDIUM: "bg-accent-secondary/10 text-accent-secondary",
  LOW: "bg-muted/10 text-muted",
};

export interface PlanPreviewProps {
  plan: Plan;
  pending?: boolean;
  canManage?: boolean;
  onApprove: () => void;
  onReject: () => void;
  onStart: () => void;
}

function StepBadge({ position, actionType }: { position: number; actionType: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-0.5 text-xs text-secondary">
      <span className="text-muted">#{position}</span>
      {actionType}
    </span>
  );
}

/** PlanPreview — the model's plan, never auto-executed: human approves or rejects (gate 2). */
export function PlanPreview({ plan, pending = false, canManage = true, onApprove, onReject, onStart }: PlanPreviewProps) {
  const tasks = plan.plan_json?.tasks ?? [];

  return (
    <section className="flex flex-col gap-4 rounded-lg border border-border bg-elevated p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-card-title font-semibold" data-testid="plan-title">
            {plan.plan_json?.title ?? plan.title}
          </h2>
          {plan.plan_json?.summary ? (
            <p className="mt-1 max-w-xl text-body text-secondary">{plan.plan_json.summary}</p>
          ) : null}
        </div>
        <p className="text-xs text-muted">v{plan.version}</p>
      </div>

      <ul className="flex flex-col gap-3">
        {tasks.map((task) => (
          <li
            key={task.position}
            className="rounded-md border border-border bg-background p-3"
            data-testid="plan-task"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-muted">#{task.position}</span>
              <span className="font-medium">{task.title}</span>
              <span
                className={cn(
                  "rounded-full px-2 py-0.5 text-xs font-medium",
                  PRIORITY_TONE[task.priority ?? "MEDIUM"] ?? "bg-muted/10 text-muted",
                )}
              >
                {task.priority ?? "MEDIUM"}
              </span>
              {task.task_type ? (
                <span className="text-xs text-muted">{task.task_type}</span>
              ) : null}
            </div>
            {task.description ? (
              <p className="mt-1 text-xs text-secondary">{task.description}</p>
            ) : null}
            {task.depends_on && task.depends_on.length > 0 ? (
              <p className="mt-1 text-xs text-muted">
                Depends on tasks #{task.depends_on.join(", #")}
              </p>
            ) : null}
            {task.steps ? (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {task.steps.map((step) => (
                  <StepBadge key={step.position} position={step.position} actionType={step.action_type} />
                ))}
              </div>
            ) : null}
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        {plan.status === "APPROVED" ? (
          <Button size="sm" onClick={onStart} disabled={pending || !canManage}>
            Start plan
          </Button>
        ) : (
          <>
            <Button size="sm" onClick={onApprove} disabled={pending || !canManage} data-testid="approve-plan">
              Approve plan
            </Button>
            <Button size="sm" variant="outline" onClick={onReject} disabled={pending || !canManage} data-testid="reject-plan">
              Reject
            </Button>
          </>
        )}
        {!canManage ? (
          <p className="text-xs text-muted">Managers can approve or reject this plan.</p>
        ) : null}
      </div>
    </section>
  );
}
