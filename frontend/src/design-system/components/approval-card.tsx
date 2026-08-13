import { AlertTriangle } from "lucide-react";

import { Button } from "@/design-system/components/button";
import type { Step } from "@/lib/tasks";

export interface ApprovalCardProps {
  step: Step;
  pending?: boolean;
  canManage?: boolean;
  onApprove: () => void;
  onReject: () => void;
}

/**
 * ApprovalCard — Phase 5 gate placeholder. Shows what step was gated and why,
 * with Approve/Reject. Full Approval Center ships in Phase 9; this only records
 * a decision — approved steps stay DEFERRED (execution is Phase 9).
 */
export function ApprovalCard({ step, pending = false, canManage = true, onApprove, onReject }: ApprovalCardProps) {
  return (
    <section
      className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/5 p-4"
      data-testid="approval-card"
    >
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
        <div>
          <h2 className="text-card-title font-semibold">Approval required</h2>
          <p className="mt-1 text-body text-secondary">
            Step #{step.position} (<code className="font-mono text-xs">{step.action_type}</code>) is
            gated because controlled actions always need a human decision before any execution.
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={onApprove} disabled={pending || !canManage} data-testid="approve-step">
          Approve step
        </Button>
        <Button size="sm" variant="outline" onClick={onReject} disabled={pending || !canManage} data-testid="reject-step">
          Reject step
        </Button>
        {!canManage ? <p className="text-xs text-muted">Managers can decide this approval.</p> : null}
      </div>
    </section>
  );
}
