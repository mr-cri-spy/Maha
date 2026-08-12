import { Button } from "@/design-system/components/button";

export default function Home() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6">
      <main className="flex w-full max-w-3xl flex-col items-center gap-6 text-center">
        <span className="rounded-full border border-border bg-elevated px-3 py-1 text-xs font-medium text-secondary">
          Mashnu AI Employee
        </span>
        <h1 className="text-title font-semibold tracking-tight">MAHA</h1>
        <p className="max-w-xl text-body leading-7 text-secondary">
          Your AI employee that plans, creates, executes, and optimizes your
          business — working 24/7.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row">
          <Button>Hire your AI employee</Button>
          <Button variant="outline">View the plan</Button>
        </div>
      </main>
    </div>
  );
}
