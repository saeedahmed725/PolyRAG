"use client";

import { FileText } from "lucide-react";
import React, { useState } from "react";
import type { SourceCitation } from "@/lib/types";

interface SourcesPopoverProps {
  sources: SourceCitation[];
  onSelectSource?: (source: SourceCitation) => void;
}

function formatPages(start?: number | null, end?: number | null): string | null {
  if (start == null) return null;
  if (end == null || end === start) return `p. ${start}`;
  return `pp. ${start}–${end}`;
}

export function SourcesPopover({ sources, onSelectSource }: SourcesPopoverProps) {
  const [open, setOpen] = useState(false);

  if (!sources || sources.length === 0) return null;

  return (
    <div className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-2.5 py-1 text-xs font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
      >
        <FileText size={12} />
        {sources.length} {sources.length === 1 ? "source" : "sources"}
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-20" onClick={() => setOpen(false)} />
          <div className="absolute bottom-9 start-0 z-30 max-h-80 w-80 overflow-y-auto rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-2 shadow-[var(--shadow)] sm:w-96">
            {sources.map((src, idx) => {
              const pages = formatPages(src.page_start, src.page_end);
              return (
                <button
                  key={`${src.chunk_id || "src"}-${idx}`}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onSelectSource?.(src);
                  }}
                  className="block w-full rounded-xl p-2.5 text-start transition hover:bg-[var(--bg-hover)]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <FileText
                        size={14}
                        className="shrink-0 text-[var(--text-secondary)]"
                      />
                      <span className="truncate text-xs font-medium text-[var(--text)]">
                        {src.file_name || "Document"}
                      </span>
                    </div>
                    <span className="shrink-0 text-[11px] text-[var(--text-muted)]">
                      {pages || `${(src.retrieval_score * 100).toFixed(0)}%`}
                    </span>
                  </div>
                  {src.section && (
                    <p
                      dir="auto"
                      className="mt-1 truncate text-[11px] text-[var(--text-secondary)]"
                    >
                      {src.section}
                    </p>
                  )}
                  {src.excerpt && (
                    <p
                      dir="auto"
                      className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-[var(--text-muted)]"
                    >
                      {src.excerpt}
                    </p>
                  )}
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
