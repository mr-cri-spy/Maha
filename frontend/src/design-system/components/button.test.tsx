import { render, screen } from "@testing-library/react";

import { Button } from "@/design-system/components/button";

describe("Button", () => {
  it("renders its label", () => {
    render(<Button>Hire your AI employee</Button>);
    expect(screen.getByRole("button", { name: /hire your ai employee/i })).toBeInTheDocument();
  });

  it("applies the default variant class", () => {
    const { container } = render(<Button>Action</Button>);
    expect(container.firstChild).toHaveClass("bg-accent");
  });

  it("renders an outline variant", () => {
    const { container } = render(<Button variant="outline">Action</Button>);
    expect(container.firstChild).toHaveClass("border-border");
  });

  it("is disabled when disabled", () => {
    render(<Button disabled>Action</Button>);
    expect(screen.getByRole("button")).toBeDisabled();
  });
});
