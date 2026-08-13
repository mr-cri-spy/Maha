import { FileText, Link as LinkIcon } from "lucide-react";

import type { RetrievedResult } from "@/lib/knowledge";

function citationAnchor(citation: RetrievedResult["citation"]): string | null {
  const { source_name, document_title, url } = citation;
  if (source_name) return source_name;
  if (document_title) return document_title;
  if (url) return url;
  return null;
}

/** RetrievalResultRow — one retrieved chunk with its citation provenance. */
export function RetrievalResultRow({ result, index }: { result: RetrievedResult; index: number }) {
  const { citation } = result;
  const anchor = citationAnchor(citation);
  return (
    <li className="flex gap-3 rounded-md border border-border bg-elevated p-3">
      <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded bg-accent/15 text-xs font-medium text-accent-secondary">
        {index}
      </span>
      <div className="min-w-0 flex-1">
        <p className="whitespace-pre-wrap text-sm leading-6 text-foreground">{result.content}</p>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          <span className="inline-flex items-center gap-1">
            <FileText className="h-3 w-3" aria-hidden />
            {anchor ?? `Document #${citation.document_id}`}
          </span>
          {citation.url ? (
            <a
              href={citation.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-accent-secondary hover:underline"
            >
              <LinkIcon className="h-3 w-3" aria-hidden />
              source
            </a>
          ) : null}
          {citation.heading ? <span>· {citation.heading}</span> : null}
          {citation.page !== null ? <span>· p.{citation.page}</span> : null}
          <span>· v{citation.version ?? "?"}</span>
          <span>· {Math.round(citation.score * 100)}%</span>
        </div>
      </div>
    </li>
  );
}