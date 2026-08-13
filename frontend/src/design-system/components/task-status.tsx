import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  CircleDashed,
  Clock,
  Loader2,
  Square,
  XCircle,
} from "lucide-react";

import { cn } from "@/lib/utils";

export type StatusTone = "success" | "running" | "queued" | "warning" | "danger" | "muted";

export interface StatusStyle {
  tone: StatusTone;
  icon: React.ComponentType<{ className?: string }>;
}

const STYLES: Record<string, StatusStyle> = {
  COMPLETED: { tone: "success", icon: CheckCircle2 },
  APPROVED: { tone: "success", icon: CheckCircle2 },
  RUNNING: { tone: "running", icon: Loader2 },
  GENERATING: { tone: "running", icon: Loader2 },
  QUEUED: { tone: "queued", icon: Clock },
  PENDING: { tone: "queued", icon: CircleDashed },
  PLANNED: { tone: "queued", icon: CircleDashed },
  WAITING_APPROVAL: { tone: "warning", icon: AlertTriangle },
  DEFERRED: { tone: "warning", icon: Clock },
  FAILED: { tone: "danger", icon: XCircle },
  CANCELLED: { tone: "muted", icon: Ban },
  SKIPPED: { tone: "muted", icon: Square },
  REJECTED: { tone: "muted", icon: XCircle },
  SUPERSEDED: { tone: "muted", icon: Ban },
  DRAFT: { tone: "queued", icon: CircleDashed },
  STALE: { tone: "muted", icon: Ban },
};

const TONE_CLASSES: Record<StatusTone, string> = {
  success: "bg-success/10 text-success",
  running: "bg-accent/10 text-accent-secondary",
  queued: "bg-accent-secondary/10 text-accent-secondary",
  warning: "bg-warning/10 text-warning",
  danger: "bg-danger/10 text-danger",
  muted: "bg-muted/10 text-muted",
};

function humanize(status: string): string {
  return status
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export interface TaskStatusProps {
  status: string;
  label?: string;
  className?: string;
}

/**
 * TaskStatus — color + text + icon, never color alone (UIUX-14). One pill for
 * plan/task/step/run statuses; tone and icon are derived from the status value.
 */
export function TaskStatus({ status, label, className }: TaskStatusProps) {
  const style = STYLES[status] ?? { tone: "muted" as const, icon: CircleDashed };
  const Icon = style.icon;
  const spinning = style.tone === "running";
  return (
    <span
      data-testid="task-status"
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium",
        TONE_CLASSES[style.tone],
        className,
      )}
    >
      <Icon className={cn("h-3.5 w-3.5 shrink-0", spinning && "animate-spin")} aria-hidden />
      <span>{label ?? humanize(status)}</span>
    </span>
  );
}

export { humanize };
