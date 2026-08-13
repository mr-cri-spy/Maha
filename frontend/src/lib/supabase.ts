import { createClient, type SupabaseClient } from "@supabase/supabase-js";

/**
 * Supabase Auth client (D-AUTH). Only the public project URL and anon key are
 * exposed to the browser (Settings §5); the service-role key and JWT secret
 * stay server-side. The backend verifies the access token itself.
 *
 * The client is created lazily so the module never throws at import time when
 * Supabase is not configured (tests, build without env).
 */
const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";

let client: SupabaseClient | null = null;

export function getSupabase(): SupabaseClient {
  if (!SUPABASE_URL || !SUPABASE_ANON_KEY) {
    throw new Error(
      "Supabase is not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY.",
    );
  }
  if (!client) {
    client = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    });
  }
  return client;
}
