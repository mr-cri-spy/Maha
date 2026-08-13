import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Loader2,
  RefreshCw,
  XCircle,
} from "lucide-react";

import { cn } from "@/lib/utils";

const STYLES: Record<string, { tone: string; icon: React.ComponentType<{ className?: string }> }> = {
  READY: { tone: "bg-success/10 text-success", icon: CheckCircle2 },
  PROCESSING: { tone: "bg-accent/10 text-accent-secondary", icon: Loader2 },
  PENDING: { tone: "bg-accent-secondary/10 text-accent-secondary", icon: CircleDashed },
  REINDEXING: { tone: "bg-accent/10 text-accent-secondary", icon: RefreshCw },
  DELETING: { tone: "bg-warning/10 text-warning", icon: AlertTriangle },
  FAILED: { tone: "bg-danger/10 text-danger", icon: XCircle },
};

function humanize(status: string): string {
  return status
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export interface DocumentStatusProps {
  status: string;
  label?: string;
  className?: string;
}

/** DocumentStatus — ingestion-state pill (color + text + icon, never color alone). */
export function DocumentStatus({ status, label, className }: DocumentStatusProps) {
  const style = STYLES[status] ?? { tone: "bg-muted/10 text-muted", icon: CircleDashed };
  const Icon = style.icon;
  const spinning = status === "PROCESSING" || status === "REINDEXING" || status === "PENDING";
  return (
    <span
      data-testid="document-status"
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium",
        style.tone,
        className,
      )}
    >
      <Icon className={cn("h-3.5 w-3.5 shrink-0", spinning && "animate-spin")} aria-hidden />
      <span>{label ?? humanize(status)}</span>
    </span>
  );
}

export { humanize as humanizeDocumentStatus };