import { fireEvent, render, screen } from "@testing-library/react";

import { PlanPreview } from "@/design-system/components/plan-preview";
import type { Plan } from "@/lib/tasks";

const plan: Plan = {
  id: 9,
  organization_id: 1,
  created_by_user_id: 1,
  goal_id: 3,
  employee_id: 2,
  title: "Q3 growth",
  status: "DRAFT",
  summary: "Focus on retention.",
  version: 1,
  generation_status: "COMPLETED",
  generation_error: null,
  generated_at: "2026-08-13T10:00:00Z",
  created_at: "2026-08-13T10:00:00Z",
  updated_at: "2026-08-13T10:00:00Z",
  plan_json: {
    title: "Q3 growth",
    summary: "Focus on retention.",
    tasks: [
      {
        position: 1,
        title: "Analyze churn",
        task_type: "ANALYSIS",
        priority: "HIGH",
        depends_on: [],
        steps: [{ position: 1, action_type: "ai_generate", input: { prompt: "churn" } }],
      },
      {
        position: 2,
        title: "Send win-back",
        task_type: "GENERATION",
        priority: "MEDIUM",
        depends_on: [1],
        steps: [{ position: 1, action_type: "controlled_action" }],
      },
    ],
  },
};

describe("PlanPreview", () => {
  it("renders the plan tasks with priority, dependencies and steps", () => {
    render(<PlanPreview plan={plan} onApprove={() => undefined} onReject={() => undefined} onStart={() => undefined} />);
    expect(screen.getByTestId("plan-title")).toHaveTextContent("Q3 growth");
    expect(screen.getByText(/Focus on retention/i)).toBeInTheDocument();
    const taskNodes = screen.getAllByTestId("plan-task");
    expect(taskNodes).toHaveLength(2);
    expect(screen.getByText("Analyze churn")).toBeInTheDocument();
    expect(screen.getByText("Depends on tasks #1")).toBeInTheDocument();
    expect(screen.getByText("ai_generate")).toBeInTheDocument();
  });

  it("lets a manager approve or reject", () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(<PlanPreview plan={plan} onApprove={onApprove} onReject={onReject} onStart={() => undefined} />);
    fireEvent.click(screen.getByTestId("approve-plan"));
    expect(onApprove).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId("reject-plan"));
    expect(onReject).toHaveBeenCalledTimes(1);
  });

  it("disables actions for non-managers", () => {
    render(<PlanPreview plan={plan} canManage={false} onApprove={() => undefined} onReject={() => undefined} onStart={() => undefined} />);
    expect(screen.getByTestId("approve-plan")).toBeDisabled();
    expect(screen.getByText(/managers can approve/i)).toBeInTheDocument();
  });

  it("switches to Start once the plan is approved", () => {
    render(
      <PlanPreview
        plan={{ ...plan, status: "APPROVED" }}
        onApprove={() => undefined}
        onReject={() => undefined}
        onStart={() => undefined}
      />,
    );
    expect(screen.queryByTestId("approve-plan")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /start plan/i })).toBeInTheDocument();
  });
});
