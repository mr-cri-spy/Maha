import type { NextConfig } from "next";

/**
 * Frontend configuration. Only PUBLIC values are exposed to the browser
 * (Settings §5). Database credentials, AI keys, OAuth secrets, and WhatsApp
 * tokens must never appear here — they belong server-side only.
 */
const nextConfig: NextConfig = {
  output: "standalone",
  env: {
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
    NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL ?? "",
    NEXT_PUBLIC_SUPABASE_ANON_KEY: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "",
  },
};

export default nextConfig;