import { render, screen } from "@testing-library/react";

import { DocumentStatus } from "@/design-system/components/document-status";
import { KnowledgeSourceCard } from "@/design-system/components/knowledge-source-card";
import { RetrievalResultRow } from "@/design-system/components/retrieval-result";
import type { KnowledgeSource, RetrievedResult } from "@/lib/knowledge";

describe("DocumentStatus", () => {
  it("renders a ready pill with label", () => {
    render(<DocumentStatus status="READY" />);
    expect(screen.getByTestId("document-status")).toHaveTextContent("Ready");
  });

  it("renders a failed status without color alone", () => {
    render(<DocumentStatus status="FAILED" />);
    expect(screen.getByTestId("document-status")).toHaveTextContent("Failed");
    expect(screen.getByTestId("document-status").className).toContain("text-danger");
  });

  it("humanizes underscore statuses", () => {
    render(<DocumentStatus status="REINDEXING" />);
    expect(screen.getByTestId("document-status")).toHaveTextContent("Reindexing");
  });
});

describe("KnowledgeSourceCard", () => {
  const source: KnowledgeSource = {
    id: 7,
    source_type: "UPLOAD",
    name: "Pricing docs",
    status: "ACTIVE",
    url: null,
    description: "Quarterly pricing sheets",
    crawl_config: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    last_ingested_at: null,
  };

  it("links to the source detail page", () => {
    render(
      <KnowledgeSourceCard source={source} documentCount={3} readyChunkCount={12} />,
    );
    expect(screen.getByTestId("source-name")).toHaveTextContent("Pricing docs");
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("href", "/knowledge/sources/7");
  });

  it("shows doc counts", () => {
    render(
      <KnowledgeSourceCard source={source} documentCount={3} readyChunkCount={12} />,
    );
    expect(screen.getByText(/3 docs/)).toBeInTheDocument();
    expect(screen.getByText(/12 ready chunks/)).toBeInTheDocument();
  });
});

describe("RetrievalResultRow", () => {
  const result: RetrievedResult = {
    chunk_id: 1,
    content: "Our pricing starts at $49 per month.",
    citation: {
      source_id: 2,
      source_name: "Pricing docs",
      document_id: 3,
      document_title: "pricing.txt",
      document_type: "TXT",
      url: null,
      position: 1,
      page: 2,
      heading: null,
      version: 1,
      score: 0.81,
    },
  };

  it("renders content and citation provenance", () => {
    render(<RetrievalResultRow result={result} index={1} />);
    expect(screen.getByText(/Our pricing starts/)).toBeInTheDocument();
    expect(screen.getByText(/Pricing docs/)).toBeInTheDocument();
    expect(screen.getByText(/p\.2/)).toBeInTheDocument();
    expect(screen.getByText(/v1/)).toBeInTheDocument();
  });
});