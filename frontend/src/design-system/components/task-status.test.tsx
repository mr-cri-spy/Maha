import { render, screen } from "@testing-library/react";

import { TaskStatus, humanize } from "@/design-system/components/task-status";

describe("TaskStatus", () => {
  it("renders color + text + icon, never color alone (UIUX-14)", () => {
    const { container } = render(<TaskStatus status="COMPLETED" />);
    const badge = screen.getByTestId("task-status");
    expect(badge).toHaveTextContent("Completed");
    expect(container.querySelector("svg")).not.toBeNull();
    expect(badge.className).toContain("bg-success/10");
  });

  it("shows a spinner for running states", () => {
    const { container } = render(<TaskStatus status="RUNNING" />);
    expect(container.querySelector("svg")?.getAttribute("class")).toContain("animate-spin");
    expect(screen.getByTestId("task-status")).toHaveTextContent("Running");
  });

  it("labels DEFERRED explicitly (never shown as complete)", () => {
    render(<TaskStatus status="DEFERRED" />);
    expect(screen.getByTestId("task-status")).toHaveTextContent("Deferred");
  });

  it("falls back to a neutral style for unknown statuses", () => {
    render(<TaskStatus status="SOMETHING_ELSE" />);
    expect(screen.getByTestId("task-status")).toHaveTextContent("Something Else");
  });
});

describe("humanize", () => {
  it("turns status codes into display labels", () => {
    expect(humanize("WAITING_APPROVAL")).toBe("Waiting Approval");
  });
});
