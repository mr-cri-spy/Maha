"use client";

import { useAuth } from "@/lib/auth";

export default function HomePage() {
  const { profile, organizations, activeOrganizationId } = useAuth();
  const active = organizations.find((m) => m.organization.id === activeOrganizationId);

  return (
    <div className="flex flex-1 flex-col gap-6 p-6">
      <header>
        <h1 className="text-section font-semibold tracking-tight">
          {active ? active.organization.name : "Welcome"}
        </h1>
        <p className="mt-1 text-body text-secondary">
          Signed in as {profile?.email}
          {active ? ` · role: ${active.role}` : ""}
        </p>
      </header>

      <div className="grid gap-4 md:grid-cols-3">
        <StatusCard title="AI Employee" value="Not set up" hint="Phase 3+ will onboard Maya here." />
        <StatusCard title="Tasks" value="0" hint="Tasks created by your AI employee will appear here." />
        <StatusCard title="Approvals" value="0" hint="Pending approvals will be shown here." />
      </div>
    </div>
  );
}

function StatusCard({ title, value, hint }: { title: string; value: string; hint: string }) {
  return (
    <section className="rounded-lg border border-border bg-elevated p-4">
      <h2 className="text-sm font-medium text-secondary">{title}</h2>
      <p className="mt-2 text-title font-semibold">{value}</p>
      <p className="mt-1 text-xs text-muted">{hint}</p>
    </section>
  );
}