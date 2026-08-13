import Link from "next/link";

import { Globe, Upload } from "lucide-react";

import { TaskStatus } from "@/design-system/components/task-status";
import type { KnowledgeSource } from "@/lib/knowledge";

const TYPE_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  WEBSITE: Globe,
  UPLOAD: Upload,
};

/** KnowledgeSourceCard — source card in the /knowledge list (name, type, status, doc counts). */
export function KnowledgeSourceCard({
  source,
  documentCount,
  readyChunkCount,
}: {
  source: KnowledgeSource;
  documentCount: number;
  readyChunkCount: number;
}) {
  const Icon = TYPE_ICON[source.source_type] ?? Upload;
  return (
    <Link
      href={`/knowledge/sources/${source.id}`}
      className="flex flex-col gap-3 rounded-lg border border-border bg-elevated p-4 transition-colors hover:border-accent/50"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Icon className="h-4 w-4 shrink-0 text-secondary" aria-hidden />
          <span className="truncate font-medium" data-testid="source-name">
            {source.name}
          </span>
        </div>
        <TaskStatus status={source.status} />
      </div>
      {source.description ? (
        <p className="line-clamp-2 text-body text-secondary">{source.description}</p>
      ) : null}
      <div className="mt-auto flex items-center gap-3 text-xs text-muted">
        <span>{source.source_type}</span>
        <span>{documentCount} doc{documentCount === 1 ? "" : "s"}</span>
        <span>{readyChunkCount} ready chunk{readyChunkCount === 1 ? "" : "s"}</span>
      </div>
    </Link>
  );
}