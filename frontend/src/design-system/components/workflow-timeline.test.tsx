import { render, screen } from "@testing-library/react";

import { WorkflowTimeline } from "@/design-system/components/workflow-timeline";
import type { TimelineEvent } from "@/lib/tasks";

const events: TimelineEvent[] = [
  {
    event_type: "task.started",
    resource_type: "task_run",
    resource_id: "2",
    user_id: null,
    outcome: "started",
    details: null,
    created_at: "2026-08-13T10:00:01Z",
  },
  {
    event_type: "task_step.completed",
    resource_type: "task_step",
    resource_id: "3",
    user_id: null,
    outcome: "completed",
    details: "{\"tokens\": 42}",
    created_at: "2026-08-13T10:00:02Z",
  },
  {
    event_type: "task.completed",
    resource_type: "task",
    resource_id: "1",
    user_id: null,
    outcome: "completed",
    details: null,
    created_at: "2026-08-13T10:00:03Z",
  },
];

describe("WorkflowTimeline", () => {
  it("renders every event in chronological order", () => {
    const { container } = render(<WorkflowTimeline events={events} />);
    const rendered = screen.getAllByTestId("timeline-event");
    expect(rendered).toHaveLength(3);
    const labels = rendered.map((node) => node.querySelector("p")?.textContent);
    expect(labels[0]).toContain("Task Started");
    expect(labels[1]).toContain("Task Step Completed");
    expect(labels[2]).toContain("Task Completed");
    expect(container.textContent).toContain('"tokens": 42');
  });

  it("shows an empty state when there are no events", () => {
    render(<WorkflowTimeline events={[]} />);
    expect(screen.getByText(/no activity recorded/i)).toBeInTheDocument();
  });

  it("sorts events regardless of input order", () => {
    const shuffled = [...events].reverse();
    const { container } = render(<WorkflowTimeline events={shuffled} />);
    const first = screen.getAllByTestId("timeline-event")[0];
    expect(first.querySelector("p")?.textContent).toContain("Task Started");
    expect(container.textContent).toContain("Task Completed");
  });
});
