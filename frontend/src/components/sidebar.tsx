"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { NAV_ITEMS } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Sidebar() {
  const pathname = usePathname();
  const {
    profile,
    organizations,
    activeOrganizationId,
    setActiveOrganization,
    signOut,
  } = useAuth();

  const activeOrg =
    organizations.find((m) => m.organization.id === activeOrganizationId) ?? null;

  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-border bg-surface">
      <div className="flex h-14 items-center border-b border-border px-4">
        <span className="font-semibold tracking-tight">MAHA</span>
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto p-2" aria-label="Primary">
        {NAV_ITEMS.map((item) => {
          const isActive = pathname === item.href;
          return (
            <Link
              key={item.slug}
              href={item.href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex h-9 items-center rounded-md px-3 text-sm transition-colors",
                isActive
                  ? "bg-elevated font-medium text-foreground"
                  : "text-secondary hover:bg-elevated hover:text-foreground",
              )}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="flex flex-col gap-2 border-t border-border p-3">
        {organizations.length > 0 ? (
          <label className="flex flex-col gap-1 text-xs">
            <span className="text-muted">Organization</span>
            <select
              value={activeOrganizationId ?? ""}
              onChange={(event) => setActiveOrganization(Number(event.target.value))}
              className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground outline-none"
            >
              {organizations.map((m) => (
                <option key={m.organization.id} value={m.organization.id}>
                  {m.organization.name} · {m.role}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className="text-xs text-muted">You are not in an organization yet.</p>
        )}

        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-xs text-secondary" title={profile?.email}>
            {profile?.email}
          </span>
          <button
            type="button"
            onClick={() => void signOut()}
            className="shrink-0 text-xs text-secondary hover:text-foreground"
          >
            Sign out
          </button>
        </div>
        {activeOrg ? (
          <p className="text-xs text-muted">Role: {activeOrg.role}</p>
        ) : null}
      </div>
    </aside>
  );
}
