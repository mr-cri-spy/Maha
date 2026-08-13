"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Globe, RefreshCw, Trash2, Upload } from "lucide-react";

import { Button } from "@/design-system/components/button";
import { DocumentStatus } from "@/design-system/components/document-status";
import { TaskStatus } from "@/design-system/components/task-status";
import { useAuth } from "@/lib/auth";
import {
  crawlSource,
  deleteDocument,
  getSource,
  listDocuments,
  reindexDocument,
  uploadDocuments,
  type KnowledgeDocument,
  type KnowledgeSourceDetail,
} from "@/lib/knowledge";

const ALLOWED = "application/pdf,.docx,.xlsx,.txt,.md,.markdown,.html,.htm";

export default function KnowledgeSourceDetailPage() {
  const params = useParams<{ id: string }>();
  const sourceId = Number(params.id);
  const { token, activeOrganizationId } = useAuth();
  const [source, setSource] = React.useState<KnowledgeSourceDetail | null>(null);
  const [documents, setDocuments] = React.useState<KnowledgeDocument[]>([]);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [uploading, setUploading] = React.useState(false);
  const [uploadNotice, setUploadNotice] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState<number | null>(null);

  const orgId = activeOrganizationId;

  async function reload() {
    if (orgId === null || !token) return;
    setLoadError(null);
    try {
      const [src, docs] = await Promise.all([
        getSource(orgId, token, sourceId),
        listDocuments(orgId, token, { sourceId }),
      ]);
      setSource(src);
      setDocuments(docs);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load source");
    }
  }

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (orgId === null || !token) return;
      setLoadError(null);
      try {
        const [src, docs] = await Promise.all([
          getSource(orgId, token, sourceId),
          listDocuments(orgId, token, { sourceId }),
        ]);
        if (!cancelled) {
          setSource(src);
          setDocuments(docs);
        }
      } catch (err) {
        if (!cancelled)
          setLoadError(err instanceof Error ? err.message : "Failed to load source");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, token, sourceId]);

  async function handleUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (files.length === 0 || orgId === null || !token) return;
    setUploading(true);
    setUploadNotice(null);
    try {
      const result = await uploadDocuments(orgId, token, sourceId, files);
      const messages = [`${result.accepted} file(s) accepted for indexing.`];
      for (const r of result.rejected) {
        messages.push(`${r.filename}: ${r.reason}`);
      }
      setUploadNotice(messages.join(" "));
      await reload();
    } catch (err) {
      setUploadNotice(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleCrawl() {
    if (orgId === null || !token) return;
    try {
      await crawlSource(orgId, token, sourceId);
      setUploadNotice("Crawl queued. New pages are indexed in the background.");
      await reload();
    } catch (err) {
      setUploadNotice(err instanceof Error ? err.message : "Crawl failed");
    }
  }

  async function handleReindex(documentId: number) {
    if (orgId === null || !token) return;
    setBusy(documentId);
    try {
      await reindexDocument(orgId, token, documentId);
      await reload();
    } catch (err) {
      setUploadNotice(err instanceof Error ? err.message : "Re-index failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleDelete(documentId: number) {
    if (orgId === null || !token) return;
    if (!window.confirm("Delete this document and its indexed chunks?")) return;
    setBusy(documentId);
    try {
      await deleteDocument(orgId, token, documentId);
      await reload();
    } catch (err) {
      setUploadNotice(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-1 flex-col gap-5 p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex items-start gap-3">
          <Link
            href="/knowledge"
            className="mt-1 inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-secondary hover:bg-elevated"
            aria-label="Back to sources"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden />
          </Link>
          <div>
            <h1 className="text-section font-semibold tracking-tight">
              {source?.name ?? "Source"}
            </h1>
            {source ? (
              <p className="mt-1 flex items-center gap-2 text-body text-secondary">
                <TaskStatus status={source.status} />
                <span>{source.source_type}</span>
                {source.source_type === "WEBSITE" && source.url ? (
                  <span className="inline-flex items-center gap-1 truncate">
                    <Globe className="h-3 w-3" aria-hidden />
                    {source.url}
                  </span>
                ) : null}
              </p>
            ) : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {source?.source_type === "WEBSITE" ? (
            <Button variant="secondary" size="sm" onClick={handleCrawl}>
              Crawl now
            </Button>
          ) : null}
          <label className="inline-flex">
            <Button asChild variant="default" size="sm">
              <span>
                <Upload className="h-4 w-4" aria-hidden />
                {uploading ? "Uploading…" : "Upload files"}
              </span>
            </Button>
            <input
              type="file"
              multiple
              accept={ALLOWED}
              className="hidden"
              onChange={handleUpload}
              disabled={uploading}
            />
          </label>
        </div>
      </header>

      {loadError ? <p className="text-sm text-danger">{loadError}</p> : null}
      {uploadNotice ? <p className="text-sm text-secondary">{uploadNotice}</p> : null}

      {documents.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-10 text-center text-body text-muted">
          No documents here yet. Upload a file to index it, or run a crawl.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {documents.map((doc) => (
            <li
              key={doc.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-elevated p-3"
            >
              <div className="min-w-0">
                <p className="truncate font-medium" data-testid="document-title">
                  {doc.title}
                </p>
                <p className="text-xs text-muted">
                  v{doc.version} · {doc.document_type} · {doc.token_estimate ?? 0} tokens
                  {doc.ingestion_error ? ` · ${doc.ingestion_error.message ?? doc.ingestion_error.code}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <DocumentStatus status={doc.ingestion_status} />
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => handleReindex(doc.id)}
                  disabled={busy === doc.id || doc.ingestion_status !== "READY"}
                  title="Re-index this document"
                >
                  <RefreshCw className="h-4 w-4" aria-hidden />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => handleDelete(doc.id)}
                  disabled={busy === doc.id}
                  title="Delete this document"
                >
                  <Trash2 className="h-4 w-4 text-danger" aria-hidden />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}