import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "@/lib/api";

describe("api", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    globalThis.fetch = vi.fn();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("requests the path against the configured API base URL", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ ok: true }, 200)));

    await api("/api/v1/me");
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/me",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("injects the Bearer token", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({}, 200)));

    await api("/api/v1/me", { token: "abc.def.ghi" });
    const [, init] = vi.mocked(fetch).mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer abc.def.ghi");
  });

  it("serializes the body as JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({}, 200)));

    await api("/api/v1/organizations", { method: "POST", body: { name: "Acme" } });
    const [, init] = vi.mocked(fetch).mock.calls[0] as [string, RequestInit];
    expect(init.body).toBe(JSON.stringify({ name: "Acme" }));
    const headers = init.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBe("application/json");
  });

  it("returns parsed JSON on success", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ id: 42 }, 200)));

    const result = await api<{ id: number }>("/api/v1/me");
    expect(result.id).toBe(42);
  });

  it("returns undefined for 204", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));

    const result = await api<undefined>("/api/v1/me", { method: "DELETE" });
    expect(result).toBeUndefined();
  });

  it("throws ApiError with the backend detail message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ detail: "Slug already in use" }, 409)),
    );

    await expect(api("/api/v1/organizations", { method: "POST", body: {} })).rejects.toEqual(
      expect.objectContaining({ status: 409, message: "Slug already in use" }),
    );
  });

  it("throws ApiError as an instance of Error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({}, 500)));

    try {
      await api("/api/v1/me");
      expect.fail("expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err).toBeInstanceOf(Error);
    }
  });
});

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}