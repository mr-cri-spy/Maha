"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { Sidebar } from "@/components/sidebar";
import { useAuth } from "@/lib/auth";

function FullPageLoader() {
  return (
    <div className="flex flex-1 items-center justify-center text-sm text-secondary">
      Loading…
    </div>
  );
}

/**
 * Protected shell for authenticated sections. Redirects to /login when there
 * is no valid session (client-side guard; the backend enforces auth on every
 * API call regardless).
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  const router = useRouter();

  React.useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/login");
    }
  }, [status, router]);

  if (status !== "authenticated") {
    return <FullPageLoader />;
  }

  return (
    <div className="flex min-h-full">
      <Sidebar />
      <main className="flex flex-1 flex-col">{children}</main>
    </div>
  );
}
