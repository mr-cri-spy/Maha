"use client";

import * as React from "react";
import { Plus, Search } from "lucide-react";

import { Button } from "@/design-system/components/button";
import { KnowledgeSourceCard } from "@/design-system/components/knowledge-source-card";
import { RetrievalResultRow } from "@/design-system/components/retrieval-result";
import { useAuth } from "@/lib/auth";
import {
  createSource,
  listSources,
  retrieve,
  type KnowledgeSource,
  type RetrieveResponse,
} from "@/lib/knowledge";

export default function KnowledgePage() {
  const { token, activeOrganizationId } = useAuth();
  const [sources, setSources] = React.useState<KnowledgeSource[]>([]);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [showAdd, setShowAdd] = React.useState(false);
  const [name, setName] = React.useState("");
  const [sourceType, setSourceType] = React.useState<"WEBSITE" | "UPLOAD">("UPLOAD");
  const [url, setUrl] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const [searching, setSearching] = React.useState(false);
  const [result, setResult] = React.useState<RetrieveResponse | null>(null);
  const [searchError, setSearchError] = React.useState<string | null>(null);

  const orgId = activeOrganizationId;

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (orgId === null || !token) return;
      setLoadError(null);
      try {
        const loaded = await listSources(orgId, token);
        if (!cancelled) setSources(loaded);
      } catch (err) {
        if (!cancelled)
          setLoadError(err instanceof Error ? err.message : "Failed to load sources");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, token]);

  async function reload() {
    if (orgId === null || !token) return;
    try {
      setSources(await listSources(orgId, token));
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load sources");
    }
  }

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    if (orgId === null || !token || !name.trim()) return;
    setCreating(true);
    try {
      await createSource(orgId, token, {
        source_type: sourceType,
        name: name.trim(),
        url: sourceType === "WEBSITE" ? url.trim() || null : null,
        crawl_config:
          sourceType === "WEBSITE"
            ? { max_pages: 50, depth: 1, rate_limit_seconds: 1 }
            : null,
      });
      setName("");
      setUrl("");
      setShowAdd(false);
      await reload();
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to create source");
    } finally {
      setCreating(false);
    }
  }

  async function handleSearch(event: React.FormEvent) {
    event.preventDefault();
    if (orgId === null || !token || !query.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      setResult(await retrieve(orgId, token, query.trim(), { k: 5 }));
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="flex flex-1 flex-col gap-5 p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-section font-semibold tracking-tight">Knowledge</h1>
          <p className="mt-1 text-body text-secondary">
            Sources your AI employee can ground answers in. Upload documents or crawl a website.
          </p>
        </div>
        <Button size="sm" onClick={() => setShowAdd((v) => !v)}>
          <Plus className="h-4 w-4" aria-hidden />
          Add source
        </Button>
      </header>

      {showAdd ? (
        <form
          onSubmit={handleCreate}
          className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-elevated p-4"
        >
          <label className="flex flex-col gap-1 text-xs text-muted">
            Type
            <select
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as "WEBSITE" | "UPLOAD")}
              className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground outline-none"
            >
              <option value="UPLOAD">Upload</option>
              <option value="WEBSITE">Website</option>
            </select>
          </label>
          <label className="flex flex-1 flex-col gap-1 text-xs text-muted">
            Name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground outline-none"
            />
          </label>
          {sourceType === "WEBSITE" ? (
            <label className="flex flex-1 flex-col gap-1 text-xs text-muted">
              URL
              <input
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://example.com/"
                required
                className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground outline-none"
              />
            </label>
          ) : null}
          <Button type="submit" size="sm" disabled={creating}>
            {creating ? "Creating…" : "Create"}
          </Button>
        </form>
      ) : null}

      {loadError ? <p className="text-sm text-danger">{loadError}</p> : null}

      {sources.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-10 text-center text-body text-muted">
          No knowledge sources yet. Add a source, then upload files or crawl a website to
          index content.
        </p>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {sources.map((source) => (
            <li key={source.id}>
              <KnowledgeSourceCard
                source={source}
                documentCount={0}
                readyChunkCount={0}
              />
            </li>
          ))}
        </ul>
      )}

      <section className="flex flex-col gap-3">
        <h2 className="text-body font-semibold tracking-tight">Search your knowledge</h2>
        <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
          <label className="relative min-w-0 flex-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
              aria-hidden
            />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ask about your indexed documents…"
              className="h-10 w-full rounded-md border border-border bg-background pl-9 pr-3 text-sm text-foreground outline-none focus:border-accent"
            />
          </label>
          <Button type="submit" disabled={searching || !query.trim()}>
            {searching ? "Searching…" : "Search"}
          </Button>
        </form>

        {searchError ? <p className="text-sm text-danger">{searchError}</p> : null}

        {result ? (
          result.results.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border p-6 text-center text-body text-muted">
              No matching content found. Try a different query.
            </p>
          ) : (
            <>
              <p className="text-xs text-muted">
                {result.total_estimate} result(s) · {result.model} · {result.dimensions}d
              </p>
              <ol className="flex flex-col gap-2">
                {result.results.map((res, i) => (
                  <RetrievalResultRow key={res.chunk_id} result={res} index={i + 1} />
                ))}
              </ol>
            </>
          )
        ) : null}
      </section>
    </div>
  );
}