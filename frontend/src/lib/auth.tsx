"use client";

import * as React from "react";

import { api, ApiError } from "@/lib/api";
import { getSupabase } from "@/lib/supabase";

export interface UserProfile {
  id: number;
  email: string;
  full_name: string | null;
}

export interface OrganizationSummary {
  id: number;
  name: string;
  slug: string;
  created_at: string;
}

export interface OrganizationMembership {
  organization: OrganizationSummary;
  role: string;
}

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: AuthStatus;
  token: string | null;
  profile: UserProfile | null;
  organizations: OrganizationMembership[];
  activeOrganizationId: number | null;
  error: string | null;
  setActiveOrganization: (id: number) => void;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

const ACTIVE_ORG_KEY = "maha.activeOrgId";

/**
 * Restores the Supabase session, then refreshes the MAHA profile and
 * organizations. The backend provisions a user on first contact, so this
 * works the first time a new Supabase identity is seen.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = React.useState<AuthStatus>("loading");
  const [token, setToken] = React.useState<string | null>(null);
  const [profile, setProfile] = React.useState<UserProfile | null>(null);
  const [organizations, setOrganizations] = React.useState<OrganizationMembership[]>([]);
  const [activeOrganizationId, setActiveOrganizationId] = React.useState<number | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const refresh = React.useCallback(async () => {
    setError(null);
    const supabase = getSupabase();
    const { data } = await supabase.auth.getSession();
    const accessToken = data.session?.access_token ?? null;
    if (!accessToken) {
      setStatus("unauthenticated");
      setToken(null);
      setProfile(null);
      setOrganizations([]);
      setActiveOrganizationId(null);
      return;
    }

    setToken(accessToken);
    try {
      const [me, memberships] = await Promise.all([
        api<UserProfile>("/api/v1/me", { token: accessToken }),
        api<OrganizationMembership[]>("/api/v1/me/organizations", { token: accessToken }),
      ]);
      setProfile(me);
      setOrganizations(memberships);

      const stored = window.localStorage.getItem(ACTIVE_ORG_KEY);
      const saved = stored ? Number(stored) : null;
      const validSaved = memberships.some((m) => m.organization.id === saved);
      setActiveOrganizationId(validSaved && saved ? saved : (memberships[0]?.organization.id ?? null));

      setStatus("authenticated");
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        // Session is invalid on the backend (e.g. expired); drop it.
        await supabase.auth.signOut();
        setStatus("unauthenticated");
        setToken(null);
        setProfile(null);
        setOrganizations([]);
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load your account");
      setStatus("unauthenticated");
    }
  }, []);

  React.useEffect(() => {
    const supabase = getSupabase();
    // Supabase emits INITIAL_SESSION with the persisted session on subscribe,
    // then SIGNED_IN / SIGNED_OUT / TOKEN_REFRESHED as auth changes. state is
    // only set from these async callbacks (not synchronously from the effect).
    const { data: sub } = supabase.auth.onAuthStateChange((event) => {
      if (
        event === "INITIAL_SESSION" ||
        event === "SIGNED_IN" ||
        event === "SIGNED_OUT" ||
        event === "TOKEN_REFRESHED"
      ) {
        void refresh();
      }
    });
    return () => {
      sub.subscription.unsubscribe();
    };
  }, [refresh]);

  const setActiveOrganization = React.useCallback((id: number) => {
    setActiveOrganizationId(id);
    window.localStorage.setItem(ACTIVE_ORG_KEY, String(id));
  }, []);

  const signOut = React.useCallback(async () => {
    window.localStorage.removeItem(ACTIVE_ORG_KEY);
    await getSupabase().auth.signOut();
    setStatus("unauthenticated");
    setToken(null);
    setProfile(null);
    setOrganizations([]);
    setActiveOrganizationId(null);
  }, []);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      status,
      token,
      profile,
      organizations,
      activeOrganizationId,
      error,
      setActiveOrganization,
      refresh,
      signOut,
    }),
    [status, token, profile, organizations, activeOrganizationId, error, setActiveOrganization, refresh, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = React.useContext(AuthContext);
  if (value === null) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return value;
}