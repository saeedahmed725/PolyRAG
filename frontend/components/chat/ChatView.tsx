"use client";

import { ArrowDown, Check, Copy, Menu } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { SourcesPopover } from "@/components/sources/SourcesPopover";
import type { ChatMessage, DocumentItem, SourceCitation } from "@/lib/types";
import { AgentTrace } from "./AgentTrace";
import { ChatComposer } from "./ChatComposer";
import { MarkdownContent } from "./MarkdownContent";

interface ChatViewProps {
  title: string | null;
  messages: ChatMessage[];
  readyDocuments: DocumentItem[];
  selectedDocumentIds: string[];
  onOpenMobileSidebar?: () => void;
  onToggleDocument: (documentId: string) => void;
  onClearDocuments: () => void;
  onUploadFile: (file: File) => Promise<void>;
  onAddUrl: (url: string) => Promise<void>;
  onSend: (question: string) => void;
  onCancel: () => void;
  onSelectSource: (source: SourceCitation) => void;
  isStreaming: boolean;
  error: string | null;
}

function formatTimestamp(iso?: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function ThinkingOrb() {
  return (
    <div
      role="status"
      aria-label="Generating response"
      className="flex items-center py-2.5"
    >
      <span className="relative flex h-3 w-3 items-center justify-center">
        <span className="animate-orb-ring absolute inline-flex h-full w-full rounded-full bg-[var(--text)]" />
        <span className="animate-orb-breathe relative inline-flex h-2.5 w-2.5 rounded-full bg-[var(--text)]" />
      </span>
    </div>
  );
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      aria-label={label}
      title={label}
      className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-muted)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
    >
      {copied ? <Check size={14} /> : <Copy size={14} />}
    </button>
  );
}

export function ChatView({
  title,
  messages,
  readyDocuments,
  selectedDocumentIds,
  onOpenMobileSidebar,
  onToggleDocument,
  onClearDocuments,
  onUploadFile,
  onAddUrl,
  onSend,
  onCancel,
  onSelectSource,
  isStreaming,
  error,
}: ChatViewProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [showScrollDown, setShowScrollDown] = useState(false);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [messages.length, messages[messages.length - 1]?.content]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowScrollDown(distance > 160);
  };

  const scrollToBottom = () => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  };

  return (
    <div className="relative flex h-full min-w-0 flex-1 flex-col bg-[var(--bg)]">
      {/* Mobile top bar */}
      <header className="flex items-center justify-between gap-2 px-3 pt-2.5 pb-1 md:hidden">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          aria-label="Open sidebar"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
        >
          <Menu size={18} />
        </button>
        {title ? (
          <div
            dir="auto"
            className="max-w-[65vw] truncate rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-3.5 py-1 text-xs font-medium text-[var(--text)] shadow-sm"
          >
            {title}
          </div>
        ) : (
          <span className="text-xs font-semibold text-[var(--text-secondary)]">
            PolyRAG
          </span>
        )}
        <div className="h-9 w-9 shrink-0" />
      </header>

      {/* Desktop centered top pill */}
      {title && (
        <header className="pointer-events-none hidden justify-center pt-3 pb-1 md:flex">
          <div
            dir="auto"
            className="pointer-events-auto max-w-md truncate rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-4 py-1 text-xs font-medium text-[var(--text)] shadow-sm"
          >
            {title}
          </div>
        </header>
      )}

      {/* Messages area */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-3 sm:px-4 pt-4 sm:pt-6 pb-4"
      >
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--bg-surface)] text-sm font-semibold text-[var(--text)]">
              PR
            </div>
            <h2 className="text-lg font-medium text-[var(--text)]">
              Ask your documents in Arabic or English
            </h2>
            <p className="mt-1 max-w-md text-sm text-[var(--text-secondary)]">
              Cross-lingual hybrid search retrieves grounded passages with page
              citations and transparent agent steps.
            </p>
          </div>
        ) : (
          <div className="mx-auto w-full max-w-3xl space-y-6">
            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div
                    key={msg.id}
                    className="group animate-msg-enter flex flex-col items-end"
                  >
                    <div
                      dir="auto"
                      className="max-w-[88%] sm:max-w-[82%] whitespace-pre-wrap rounded-3xl bg-[var(--bg-bubble)] px-4 py-3 text-[0.95rem] leading-relaxed text-[var(--text)]"
                    >
                      {msg.content}
                    </div>
                    <div className="mt-1 flex items-center gap-1 opacity-100 transition-opacity duration-150 focus-within:opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
                      <CopyButton text={msg.content} label="Copy message" />
                    </div>
                  </div>
                );
              }
              const isWaitingFirstEvent =
                Boolean(msg.isStreaming) &&
                !msg.content &&
                !msg.liveThinking &&
                !msg.liveToolName &&
                (msg.steps?.length ?? 0) === 0;
              const timestamp = formatTimestamp(msg.created_at);
              return (
                <div key={msg.id} className="animate-msg-enter space-y-1">
                  <AgentTrace
                    steps={msg.steps || []}
                    isStreaming={msg.isStreaming}
                    liveThinking={msg.liveThinking}
                    liveToolName={msg.liveToolName}
                    liveToolQuery={msg.liveToolQuery}
                  />
                  {isWaitingFirstEvent && <ThinkingOrb />}
                  {msg.content && <MarkdownContent content={msg.content} />}
                  {!msg.isStreaming && (
                    <div className="flex items-center gap-2 pt-1.5">
                      <SourcesPopover
                        sources={msg.sources || []}
                        onSelectSource={onSelectSource}
                      />
                      {msg.content && (
                        <CopyButton text={msg.content} label="Copy answer" />
                      )}
                      {timestamp && (
                        <span
                          suppressHydrationWarning
                          className="text-[11px] tabular-nums text-[var(--text-muted)]"
                        >
                          {timestamp}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
            {error && (
              <div className="rounded-2xl border border-[var(--danger)]/30 bg-[var(--danger)]/10 px-4 py-2.5 text-xs text-[var(--danger)]">
                {error}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Scroll to bottom floating pill */}
      {showScrollDown && (
        <button
          type="button"
          onClick={scrollToBottom}
          aria-label="Scroll to bottom"
          className="absolute bottom-24 left-1/2 z-10 flex h-8 w-8 -translate-x-1/2 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] text-[var(--text-secondary)] shadow-[var(--shadow)] transition hover:text-[var(--text)]"
        >
          <ArrowDown size={15} />
        </button>
      )}

      <ChatComposer
        readyDocuments={readyDocuments}
        selectedDocumentIds={selectedDocumentIds}
        onToggleDocument={onToggleDocument}
        onClearDocuments={onClearDocuments}
        onUploadFile={onUploadFile}
        onAddUrl={onAddUrl}
        onSend={onSend}
        onCancel={onCancel}
        isStreaming={isStreaming}
      />
    </div>
  );
}
