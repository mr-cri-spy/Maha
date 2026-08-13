import Link from "next/link";

import { TaskStatus } from "@/design-system/components/task-status";
import type { Task } from "@/lib/tasks";
import { cn } from "@/lib/utils";

const PRIORITY_TONE: Record<string, string> = {
  HIGH: "bg-danger/10 text-danger",
  CRITICAL: "bg-danger/10 text-danger",
  MEDIUM: "bg-accent-secondary/10 text-accent-secondary",
  LOW: "bg-muted/10 text-muted",
};

export interface TaskCardProps {
  task: Task;
}

/** TaskCard — grid card in the /tasks list showing status (never color alone) + priority. */
export function TaskCard({ task }: TaskCardProps) {
  return (
    <Link
      href={`/tasks/${task.id}`}
      className="flex flex-col gap-3 rounded-lg border border-border bg-elevated p-4 transition-colors hover:border-accent/50"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium" data-testid="task-title">
            {task.title}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            Task #{task.position} · {task.task_type}
          </p>
        </div>
        <TaskStatus status={task.status} />
      </div>
      {task.description ? (
        <p className="line-clamp-2 text-body text-secondary">{task.description}</p>
      ) : null}
      <div className="mt-auto flex items-center gap-2 text-xs">
        <span
          className={cn(
            "rounded-full px-2 py-0.5 font-medium",
            PRIORITY_TONE[task.priority] ?? "bg-muted/10 text-muted",
          )}
        >
          {task.priority}
        </span>
        {task.depends_on && task.depends_on.length > 0 ? (
          <span className="text-muted" title={`Depends on ${task.depends_on.length} task(s)`}>
            {task.depends_on.length} dep{task.depends_on.length === 1 ? "" : "s"}
          </span>
        ) : null}
      </div>
    </Link>
  );
}
