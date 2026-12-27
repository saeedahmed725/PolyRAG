"use client";

import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Link2,
  Loader2,
  Menu,
  RotateCcw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import React, { useMemo, useRef, useState } from "react";
import type { DocumentItem } from "@/lib/types";

interface LibraryViewProps {
  documents: DocumentItem[];
  onOpenMobileSidebar?: () => void;
  onUploadFile: (file: File) => Promise<void>;
  onAddUrl: (url: string) => Promise<void>;
  onRetryDocument: (documentId: string) => Promise<void>;
  onDeleteDocument: (documentId: string) => Promise<void>;
}

type FilterTab = "all" | "ready" | "processing" | "failed";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function StatusBadge({ doc }: { doc: DocumentItem }) {
  if (doc.status === "ready") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--success)]/12 px-2 py-0.5 text-[11px] font-medium text-[var(--success)]">
        <CheckCircle2 size={11} />
        Ready
      </span>
    );
  }
  if (doc.status === "pending" || doc.status === "processing") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-blue)]/12 px-2 py-0.5 text-[11px] font-medium text-[var(--accent-blue)]">
        <Loader2 size={11} className="animate-spin" />
        {doc.processing_stage}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--danger)]/12 px-2 py-0.5 text-[11px] font-medium text-[var(--danger)]">
      <AlertCircle size={11} />
      {doc.status === "needs_ocr" ? "Needs OCR" : "Failed"}
    </span>
  );
}

export function LibraryView({
  documents,
  onOpenMobileSidebar,
  onUploadFile,
  onAddUrl,
  onRetryDocument,
  onDeleteDocument,
}: LibraryViewProps) {
  const [filter, setFilter] = useState<FilterTab>("all");
  const [search, setSearch] = useState("");
  const [dragging, setDragging] = useState(false);
  const [urlOpen, setUrlOpen] = useState(false);
  const [urlValue, setUrlValue] = useState("");
  const [urlSubmitting, setUrlSubmitting] = useState(false);
  const [urlError, setUrlError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleSubmitUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = urlValue.trim();
    if (!trimmed || urlSubmitting) return;
    setUrlError(null);
    setUrlSubmitting(true);
    try {
      await onAddUrl(trimmed);
      setUrlValue("");
      setUrlOpen(false);
    } catch (err) {
      setUrlError(err instanceof Error ? err.message : "Failed to add URL");
    } finally {
      setUrlSubmitting(false);
    }
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return documents.filter((doc) => {
      if (q && !doc.file_name.toLowerCase().includes(q)) return false;
      if (filter === "ready") return doc.status === "ready";
      if (filter === "processing")
        return doc.status === "pending" || doc.status === "processing";
      if (filter === "failed")
        return doc.status === "failed" || doc.status === "needs_ocr";
      return true;
    });
  }, [documents, filter, search]);

  const handleFiles = async (files: FileList | null) => {
    if (!files) return;
    for (const file of Array.from(files)) {
      await onUploadFile(file);
    }
  };

  const tabs: { id: FilterTab; label: string }[] = [
    { id: "all", label: "All" },
    { id: "ready", label: "Ready" },
    { id: "processing", label: "Processing" },
    { id: "failed", label: "Failed" },
  ];

  return (
    <div
      className={`flex h-full flex-1 flex-col bg-[var(--bg)] transition ${
        dragging ? "ring-2 ring-inset ring-[var(--accent-blue)]" : ""
      }`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        void handleFiles(e.dataTransfer.files);
      }}
    >
      <div className="mx-auto flex w-full max-w-4xl min-w-0 flex-1 flex-col px-4 sm:px-6 pt-4 sm:pt-8 pb-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenMobileSidebar}
              aria-label="Open sidebar"
              className="flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)] md:hidden"
            >
              <Menu size={18} />
            </button>
            <h1 className="text-xl font-semibold text-[var(--text)]">Library</h1>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            accept=".pdf,.docx,.pptx,.xlsx,.html,.htm,.md,.csv,.epub,.tex"
            onChange={(e) => {
              void handleFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setUrlOpen((v) => !v);
                setUrlError(null);
              }}
              className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-4 py-2 text-xs font-medium text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
            >
              <Link2 size={14} />
              Add URL
            </button>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-4 py-2 text-xs font-medium text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
            >
              <Upload size={14} />
              Upload files
            </button>
          </div>
        </div>

        {urlOpen && (
          <form
            onSubmit={(e) => void handleSubmitUrl(e)}
            className="mt-4 flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-3"
          >
            <div className="flex flex-wrap sm:flex-nowrap items-center gap-2">
              <input
                type="url"
                required
                value={urlValue}
                onChange={(e) => setUrlValue(e.target.value)}
                placeholder="https://example.com/article-or-file.pdf"
                className="min-w-0 flex-1 rounded-xl border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--text)] outline-none focus:border-[var(--border-strong)]"
              />
              <button
                type="submit"
                disabled={urlSubmitting || !urlValue.trim()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-3.5 py-2 text-xs font-medium text-[var(--accent-fg)] transition hover:opacity-90 disabled:opacity-40"
              >
                {urlSubmitting && <Loader2 size={12} className="animate-spin" />}
                Add
              </button>
              <button
                type="button"
                onClick={() => {
                  setUrlOpen(false);
                  setUrlError(null);
                }}
                className="rounded-xl px-3 py-2 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
              >
                Cancel
              </button>
            </div>
            {urlError && (
              <p className="text-xs text-[var(--danger)]">{urlError}</p>
            )}
          </form>
        )}

        {/* Filter pills & search */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-1.5">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                  filter === tab.id
                    ? "bg-[var(--bg-active)] text-[var(--text)]"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="relative w-full max-w-xs">
            <Search
              size={14}
              className="pointer-events-none absolute top-1/2 start-3 -translate-y-1/2 text-[var(--text-muted)]"
            />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search documents..."
              className="w-full rounded-full border border-[var(--border)] bg-[var(--bg-surface)] py-1.5 ps-8 pe-3 text-xs text-[var(--text)] outline-none focus:border-[var(--border-strong)]"
            />
          </div>
        </div>

        {/* 3-column grid */}
        <div className="mt-6 flex-1 overflow-y-auto">
          {filtered.length === 0 ? (
            <div className="flex h-64 flex-col items-center justify-center rounded-3xl border border-dashed border-[var(--border-strong)] text-center">
              <FileText size={28} className="mb-2 text-[var(--text-muted)]" />
              <p className="text-sm font-medium text-[var(--text)]">
                No documents found
              </p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Drop PDF, DOCX, Markdown, or Office files here to index them.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
              {filtered.map((doc) => (
                <div
                  key={doc.id}
                  className="group relative flex flex-col items-center justify-between rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-5 text-center transition hover:border-[var(--border-strong)]"
                >
                  <div className="absolute top-2.5 end-2.5 flex items-center gap-1 opacity-100 transition sm:opacity-0 sm:group-hover:opacity-100">
                    {(doc.status === "failed" || doc.status === "needs_ocr") && (
                      <button
                        type="button"
                        onClick={() => onRetryDocument(doc.id)}
                        aria-label={`Retry ${doc.file_name}`}
                        className="flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
                      >
                        <RotateCcw size={13} />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onDeleteDocument(doc.id)}
                      aria-label={`Delete ${doc.file_name}`}
                      className="flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--danger)]"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>

                  <div className="mb-2.5 flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--bg-surface)] text-[10px] font-bold uppercase text-[var(--text-secondary)]">
                    {doc.file_type}
                  </div>
                  <p
                    dir="auto"
                    className="w-full truncate text-sm font-medium text-[var(--text)]"
                  >
                    {doc.file_name}
                  </p>
                  <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                    {doc.file_size === 0 ? "URL" : formatBytes(doc.file_size)}
                    {doc.status === "ready" ? ` · ${doc.chunk_count} chunks` : ""}
                  </p>
                  <div className="mt-3">
                    <StatusBadge doc={doc} />
                  </div>
                  {doc.error_message && (
                    <p
                      title={doc.error_message}
                      className="mt-2 line-clamp-1 w-full text-[11px] text-[var(--danger)]"
                    >
                      {doc.error_message}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
