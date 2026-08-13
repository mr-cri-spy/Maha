/**
 * Typed client for the Phase 6 Knowledge Engine APIs.
 *
 * Mirrors the backend response shapes in `app/modules/knowledge/schemas.py`.
 * Everything is org-scoped in the URL path (`/organizations/{id}/knowledge`),
 * auth is injected per call from the current session (via `api`).
 */

import { api } from "@/lib/api";

export interface KnowledgeSource {
  id: number;
  source_type: string;
  name: string;
  status: string;
  url: string | null;
  description: string | null;
  crawl_config: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  last_ingested_at: string | null;
}

export interface KnowledgeSourceDetail extends KnowledgeSource {
  document_count: number;
  ready_chunk_count: number;
}

export interface KnowledgeDocument {
  id: number;
  source_id: number;
  document_type: string;
  title: string;
  path: string;
  ingestion_status: string;
  ingestion_error: { code?: string; message?: string } | null;
  version: number;
  content_hash: string | null;
  char_count: number | null;
  token_estimate: number | null;
  source_url: string | null;
  embed_model: string | null;
  embed_dimensions: number | null;
  indexed_at: string | null;
  created_at: string;
}

export interface KnowledgeDocumentDetail extends KnowledgeDocument {
  content_preview: string;
}

export interface UploadResult {
  document_ids: number[];
  accepted: number;
  rejected: Array<{ filename: string; reason: string; code: string }>;
}

export interface CrawlResult {
  source_id: number;
  job: string;
}

export interface ReindexResult {
  document_id: number;
  ingestion_status: string;
}

export interface DeleteResult {
  deleted: number;
}

export interface RetrievalCitation {
  source_id: number;
  source_name: string | null;
  document_id: number;
  document_title: string | null;
  document_type: string | null;
  url: string | null;
  position: number;
  page: number | null;
  heading: string | null;
  version: number | null;
  score: number;
}

export interface RetrievedResult {
  chunk_id: number;
  content: string;
  citation: RetrievalCitation;
}

export interface RetrieveResponse {
  query: string;
  results: RetrievedResult[];
  total_estimate: number;
  model: string;
  dimensions: number;
}

function orgPath(organizationId: number, path: string): string {
  return `/organizations/${organizationId}/knowledge${path}`;
}

export async function listSources(
  organizationId: number,
  token: string,
  filters: { sourceType?: string; status?: string } = {},
): Promise<KnowledgeSource[]> {
  const params = new URLSearchParams();
  if (filters.sourceType !== undefined) params.set("source_type", filters.sourceType);
  if (filters.status !== undefined) params.set("status", filters.status);
  const qs = params.toString();
  return api<KnowledgeSource[]>(orgPath(organizationId, `/sources${qs ? `?${qs}` : ""}`), {
    token,
  });
}

export async function createSource(
  organizationId: number,
  token: string,
  values: {
    source_type: "WEBSITE" | "UPLOAD";
    name: string;
    url?: string | null;
    description?: string | null;
    crawl_config?: Record<string, unknown> | null;
  },
): Promise<KnowledgeSource> {
  return api<KnowledgeSource>(orgPath(organizationId, "/sources"), {
    method: "POST",
    token,
    body: {
      source_type: values.source_type,
      name: values.name,
      url: values.url ?? null,
      description: values.description ?? null,
      crawl_config: values.crawl_config ?? null,
      metadata: null,
    },
  });
}

export async function getSource(
  organizationId: number,
  token: string,
  sourceId: number,
): Promise<KnowledgeSourceDetail> {
  return api<KnowledgeSourceDetail>(orgPath(organizationId, `/sources/${sourceId}`), {
    token,
  });
}

export async function setSourceStatus(
  organizationId: number,
  token: string,
  sourceId: number,
  action: "activate" | "disable" | "archive",
): Promise<KnowledgeSource> {
  return api<KnowledgeSource>(orgPath(organizationId, `/sources/${sourceId}/status`), {
    method: "POST",
    token,
    body: { action },
  });
}

export async function crawlSource(
  organizationId: number,
  token: string,
  sourceId: number,
): Promise<CrawlResult> {
  return api<CrawlResult>(orgPath(organizationId, `/sources/${sourceId}/crawl`), {
    method: "POST",
    token,
  });
}

export async function listDocuments(
  organizationId: number,
  token: string,
  filters: { sourceId?: number; ingestionStatus?: string } = {},
): Promise<KnowledgeDocument[]> {
  const params = new URLSearchParams();
  if (filters.sourceId !== undefined) params.set("source_id", String(filters.sourceId));
  if (filters.ingestionStatus !== undefined)
    params.set("ingestion_status", filters.ingestionStatus);
  const qs = params.toString();
  return api<KnowledgeDocument[]>(orgPath(organizationId, `/documents${qs ? `?${qs}` : ""}`), {
    token,
  });
}

export async function getDocumentDetail(
  organizationId: number,
  token: string,
  documentId: number,
): Promise<KnowledgeDocumentDetail> {
  return api<KnowledgeDocumentDetail>(
    orgPath(organizationId, `/documents/${documentId}`),
    { token },
  );
}

export async function reindexDocument(
  organizationId: number,
  token: string,
  documentId: number,
): Promise<ReindexResult> {
  return api<ReindexResult>(orgPath(organizationId, `/documents/${documentId}/reindex`), {
    method: "POST",
    token,
  });
}

export async function deleteDocument(
  organizationId: number,
  token: string,
  documentId: number,
): Promise<DeleteResult> {
  return api<DeleteResult>(orgPath(organizationId, `/documents/${documentId}`), {
    method: "DELETE",
    token,
  });
}

export async function uploadDocuments(
  organizationId: number,
  token: string,
  sourceId: number,
  files: File[],
): Promise<UploadResult> {
  return uploadWithForm<UploadResult>(
    orgPath(organizationId, `/sources/${sourceId}/documents/upload`),
    files,
    token,
  );
}

/** Multi-part upload; plain `api()` is JSON-only so this builds FormData directly. */
async function uploadWithForm<T>(path: string, files: File[], token: string): Promise<T> {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}${path}`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    body: form,
  });
  if (!response.ok) {
    throw new Error(`Upload failed with status ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function retrieve(
  organizationId: number,
  token: string,
  query: string,
  options: { k?: number; minScore?: number; sourceId?: number } = {},
): Promise<RetrieveResponse> {
  const params = new URLSearchParams({ query });
  params.set("k", String(options.k ?? 5));
  if (options.minScore !== undefined) params.set("min_score", String(options.minScore));
  if (options.sourceId !== undefined) params.set("source_id", String(options.sourceId));
  const qs = params.toString();
  return api<RetrieveResponse>(orgPath(organizationId, `/retrieve?${qs}`), { token });
}