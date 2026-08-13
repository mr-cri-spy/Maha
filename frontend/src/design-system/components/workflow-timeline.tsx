import {
  Activity,
  AlertTriangle,
  Ban,
  Check,
  CheckCircle2,
  Clock,
  Play,
  Plus,
  RotateCcw,
  Square,
  X,
  XCircle,
} from "lucide-react";

import type { TimelineEvent } from "@/lib/tasks";
import { cn } from "@/lib/utils";
import { humanize } from "@/design-system/components/task-status";

const EVENT_ICON: Record<string, { icon: React.ComponentType<{ className?: string }>; tone: string }> = {
  completed: { icon: CheckCircle2, tone: "text-success" },
  approved: { icon: Check, tone: "text-success" },
  started: { icon: Play, tone: "text-accent-secondary" },
  created: { icon: Plus, tone: "text-muted" },
  queued: { icon: Clock, tone: "text-accent-secondary" },
  retried: { icon: RotateCcw, tone: "text-accent-secondary" },
  failed: { icon: XCircle, tone: "text-danger" },
  rejected: { icon: X, tone: "text-danger" },
  cancelled: { icon: Ban, tone: "text-muted" },
  skipped: { icon: Square, tone: "text-muted" },
  superseded: { icon: Ban, tone: "text-muted" },
  reconciled: { icon: AlertTriangle, tone: "text-warning" },
  updated: { icon: Activity, tone: "text-muted" },
};

export function eventIcon(eventType: string): { icon: React.ComponentType<{ className?: string }>; tone: string } {
  const tail = eventType.split(".").pop() ?? eventType;
  return EVENT_ICON[tail] ?? { icon: Activity, tone: "text-muted" };
}

function eventLabel(eventType: string): string {
  return humanize(eventType.replace(/\./g, " "));
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

function eventDetails(event: TimelineEvent): string {
  if (event.details) {
    try {
      const parsed: unknown = JSON.parse(event.details);
      if (parsed !== null && typeof parsed === "object") {
        return JSON.stringify(parsed, null, 2);
      }
    } catch {
      // plain string details pass through below
    }
    return event.details;
  }
  return event.outcome || "No details";
}

export interface WorkflowTimelineProps {
  events: TimelineEvent[];
}

/** WorkflowTimeline — audit-derived task timeline (UIUX-22): icon + text, never color alone. */
export function WorkflowTimeline({ events }: WorkflowTimelineProps) {
  if (events.length === 0) {
    return <p className="text-body text-muted">No activity recorded yet.</p>;
  }

  const sorted = [...events].sort((a, b) => a.created_at.localeCompare(b.created_at));

  return (
    <ol className="relative space-y-4 border-l border-border pl-5">
      {sorted.map((event, index) => {
        const { icon: Icon, tone } = eventIcon(event.event_type);
        return (
          <li key={`${event.created_at}-${index}`} className="relative" data-testid="timeline-event">
            <span
              className={cn(
                "absolute -left-[30px] flex h-6 w-6 items-center justify-center rounded-full border border-border bg-elevated",
                tone,
              )}
              aria-hidden
            >
              <Icon className="h-3.5 w-3.5" />
            </span>
            <p className="text-sm font-medium">{eventLabel(event.event_type)}</p>
            <p className="text-xs text-muted">{formatTime(event.created_at)}</p>
            <pre className="mt-1 whitespace-pre-wrap rounded-md bg-background p-2 font-mono text-xs text-secondary">
              {eventDetails(event)}
            </pre>
          </li>
        );
      })}
    </ol>
  );
}
