"use client";

import {
  Check,
  ChevronDown,
  Copy,
  Download,
  FileText,
  Info,
  Library,
  Maximize2,
  Minimize2,
  X,
} from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { MarkdownContent } from "@/components/chat/MarkdownContent";
import type { SourceCitation } from "@/lib/types";

interface SourceDrawerProps {
  source: SourceCitation | null;
  onClose: () => void;
  onOpenInLibrary?: (source: SourceCitation) => void;
}

function formatPages(start?: number | null, end?: number | null): string | null {
  if (start == null) return null;
  if (end == null || end === start) return `Page ${start}`;
  return `Pages ${start}–${end}`;
}

function formatScore(score?: number | null): string {
  if (score == null || Number.isNaN(score)) return "—";
  return `${(score * 100).toFixed(1)}%`;
}

export function SourceDrawer({
  source,
  onClose,
  onOpenInLibrary,
}: SourceDrawerProps) {
  const [copied, setCopied] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [isDesktop, setIsDesktop] = useState(true);
  const [width, setWidth] = useState(520);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const update = () => setIsDesktop(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const draggingRef = useRef<{ startX: number; startWidth: number } | null>(
    null,
  );

  // Close dropdown when clicking outside.
  useEffect(() => {
    if (!menuOpen) return;
    const handleClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [menuOpen]);

  // Reset info/menu when switching source.
  useEffect(() => {
    setMenuOpen(false);
    setShowInfo(false);
  }, [source?.chunk_id, source?.document_id]);

  // Pointer drag handlers for manual horizontal resize.
  useEffect(() => {
    const handlePointerMove = (e: PointerEvent) => {
      if (!draggingRef.current) return;
      const { startX, startWidth } = draggingRef.current;
      const delta = startX - e.clientX;
      const maxWidth = Math.max(480, window.innerWidth - 360);
      const next = Math.min(maxWidth, Math.max(320, startWidth + delta));
      setWidth(next);
    };
    const handlePointerUp = () => {
      draggingRef.current = null;
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };
    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
    };
  }, []);

  if (!source) return null;

  const content = source.text || source.excerpt || "";
  const pages = formatPages(source.page_start, source.page_end);
  const displayName = source.file_name || "Document";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  const handleDownload = () => {
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safeName = displayName.replace(/\.[^.]+$/, "");
    a.href = url;
    a.download = `${safeName}_chunk.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleStartResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    draggingRef.current = { startX: e.clientX, startWidth: width };
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";
  };

  const fullScreen = expanded || !isDesktop;

  return (
    <aside
      style={fullScreen ? undefined : { width: `${width}px` }}
      className={
        fullScreen
          ? "fixed inset-0 z-40 flex h-full w-full flex-col bg-[var(--bg)]"
          : "animate-drawer-enter relative flex h-full shrink-0 flex-col border-s border-[var(--border)] bg-[var(--bg)]"
      }
    >
      {/* Draggable resize handle */}
      {!fullScreen && (
        <div
          onPointerDown={handleStartResize}
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize source panel"
          className="absolute inset-y-0 -start-1 z-20 w-2 cursor-col-resize transition-colors hover:bg-[var(--border)]"
        />
      )}

      {/* ChatGPT-style floating pill header */}
      <div className="flex items-center justify-between gap-2 px-3 sm:px-4 py-3">
        {/* Start pill + dropdown */}
        <div ref={menuRef} className="relative min-w-0">
          <button
            type="button"
            onClick={() => setMenuOpen((v) => !v)}
            className="flex max-w-[180px] sm:max-w-[260px] items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-3 py-1.5 text-sm font-medium text-[var(--text)] shadow-sm transition hover:bg-[var(--bg-hover)]"
          >
            <FileText size={14} className="shrink-0 text-[var(--text-secondary)]" />
            <span className="truncate">{displayName}</span>
            <ChevronDown
              size={14}
              className={`shrink-0 text-[var(--text-muted)] transition-transform ${menuOpen ? "rotate-180" : ""}`}
            />
          </button>

          {menuOpen && (
            <div className="absolute start-0 top-full z-30 mt-2 w-60 rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-1.5 shadow-lg">
              <div className="flex items-start gap-2.5 px-2.5 py-2">
                <FileText
                  size={15}
                  className="mt-0.5 shrink-0 text-[var(--text-secondary)]"
                />
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-[var(--text)]">
                    {displayName}
                  </p>
                  <p className="text-xs text-[var(--text-muted)]">
                    {pages || "Library"}
                  </p>
                </div>
              </div>
              <div className="my-1 h-px bg-[var(--border)]" />
              <button
                type="button"
                onClick={() => {
                  setShowInfo((v) => !v);
                  setMenuOpen(false);
                }}
                className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-start text-sm text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
              >
                <Info size={15} className="text-[var(--text-secondary)]" />
                <span>File info</span>
              </button>
              {onOpenInLibrary && (
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenInLibrary(source);
                  }}
                  className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-start text-sm text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
                >
                  <Library size={15} className="text-[var(--text-secondary)]" />
                  <span>Open in Library</span>
                </button>
              )}
            </div>
          )}
        </div>

        {/* End floating pill action cluster */}
        <div className="flex shrink-0 items-center gap-1.5">
          <div className="flex items-center rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] p-0.5 shadow-sm">
            <button
              type="button"
              onClick={handleCopy}
              aria-label="Copy chunk text"
              title="Copy"
              className="flex h-8 w-8 items-center justify-center rounded-full text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              {copied ? <Check size={15} /> : <Copy size={15} />}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              aria-label="Download chunk"
              title="Download"
              className="flex h-8 w-8 items-center justify-center rounded-full text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              <Download size={15} />
            </button>
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              aria-label={expanded ? "Restore panel size" : "Expand panel"}
              title={expanded ? "Restore" : "Expand"}
              className="hidden h-8 w-8 items-center justify-center rounded-full text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)] lg:flex"
            >
              {expanded ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close source panel"
            title="Close"
            className="flex h-9 w-9 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] text-[var(--text-secondary)] shadow-sm transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
          >
            <X size={16} />
          </button>
        </div>
      </div>

      {/* Collapsible File info panel */}
      {showInfo && (
        <div className="mx-4 mb-3 rounded-2xl border border-[var(--border)] bg-[var(--bg-sidebar)] p-3.5 text-xs">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-medium text-[var(--text)]">File info</span>
            <button
              type="button"
              onClick={() => setShowInfo(false)}
              className="text-[var(--text-muted)] hover:text-[var(--text)]"
            >
              Hide
            </button>
          </div>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
            <div>
              <dt className="text-[var(--text-muted)]">Pages</dt>
              <dd className="text-[var(--text)]">{pages || "—"}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Match score</dt>
              <dd className="text-[var(--text)]">
                {formatScore(source.retrieval_score)}
              </dd>
            </div>
            {source.section && (
              <div className="col-span-2">
                <dt className="text-[var(--text-muted)]">Section</dt>
                <dd dir="auto" className="text-[var(--text)]">
                  {source.section}
                </dd>
              </div>
            )}
            {source.chunk_id && (
              <div className="col-span-2">
                <dt className="text-[var(--text-muted)]">Chunk ID</dt>
                <dd className="truncate font-mono text-[11px] text-[var(--text-secondary)]">
                  {source.chunk_id}
                </dd>
              </div>
            )}
            {source.document_id && (
              <div className="col-span-2">
                <dt className="text-[var(--text-muted)]">Document ID</dt>
                <dd className="truncate font-mono text-[11px] text-[var(--text-secondary)]">
                  {source.document_id}
                </dd>
              </div>
            )}
            {source.point_id && (
              <div className="col-span-2">
                <dt className="text-[var(--text-muted)]">Vector Point ID</dt>
                <dd className="truncate font-mono text-[11px] text-[var(--text-secondary)]">
                  {source.point_id}
                </dd>
              </div>
            )}
          </dl>
        </div>
      )}

      {/* Section header */}
      {source.section && (
        <div className="border-y border-[var(--border)] bg-[var(--bg-sidebar)] px-5 py-2.5">
          <p
            dir="auto"
            className="text-xs font-medium text-[var(--text-secondary)]"
          >
            {source.section}
          </p>
        </div>
      )}

      {/* Full chunk content */}
      <div className="flex-1 overflow-y-auto px-5 py-4">
        <MarkdownContent content={content} />
      </div>
    </aside>
  );
}
