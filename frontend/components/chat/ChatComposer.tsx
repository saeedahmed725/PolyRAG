"use client";

import { ArrowUp, Check, FileText, Plus, Square, Upload, X } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import type { DocumentItem } from "@/lib/types";

interface ChatComposerProps {
  readyDocuments: DocumentItem[];
  selectedDocumentIds: string[];
  onToggleDocument: (documentId: string) => void;
  onClearDocuments: () => void;
  onUploadFile: (file: File) => Promise<void>;
  onSend: (question: string) => void;
  onCancel: () => void;
  isStreaming: boolean;
  disabled?: boolean;
}

export function ChatComposer({
  readyDocuments,
  selectedDocumentIds,
  onToggleDocument,
  onClearDocuments,
  onUploadFile,
  onSend,
  onCancel,
  isStreaming,
  disabled,
}: ChatComposerProps) {
  const [text, setText] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  const selectedDocs = readyDocuments.filter((d) =>
    selectedDocumentIds.includes(d.id),
  );

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed || isStreaming || disabled) return;
    onSend(trimmed);
    setText("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    setMenuOpen(false);
    if (file) {
      await onUploadFile(file);
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-5 pt-2">
      {selectedDocs.length > 0 && (
        <div className="mb-2 flex flex-wrap items-center gap-1.5 px-2">
          {selectedDocs.map((doc) => (
            <span
              key={doc.id}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs text-[var(--text)]"
            >
              <FileText size={11} />
              <span className="max-w-[160px] truncate">{doc.file_name}</span>
              <button
                type="button"
                onClick={() => onToggleDocument(doc.id)}
                aria-label={`Remove filter ${doc.file_name}`}
                className="text-[var(--text-muted)] hover:text-[var(--text)]"
              >
                <X size={12} />
              </button>
            </span>
          ))}
          {selectedDocs.length > 1 && (
            <button
              type="button"
              onClick={onClearDocuments}
              className="text-[11px] text-[var(--text-muted)] hover:text-[var(--text)]"
            >
              Clear all
            </button>
          )}
        </div>
      )}

      <div className="relative flex items-end gap-2 rounded-3xl border border-[var(--border)] bg-[var(--bg-elevated)] px-3 py-2.5 shadow-[var(--shadow)] transition focus-within:border-[var(--border-strong)]">
        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          accept=".pdf,.docx,.pptx,.xlsx,.html,.htm,.md,.csv,.epub,.tex"
          onChange={handleFileChange}
        />

        {/* + Action Menu */}
        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setMenuOpen((v) => !v);
              setFilterOpen(false);
            }}
            aria-label="Add file or filter documents"
            className="flex h-8 w-8 items-center justify-center rounded-full text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
          >
            <Plus size={18} />
          </button>

          {menuOpen && (
            <>
              <div
                className="fixed inset-0 z-20"
                onClick={() => {
                  setMenuOpen(false);
                  setFilterOpen(false);
                }}
              />
              <div className="absolute bottom-11 start-0 z-30 w-56 rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-1.5 shadow-[var(--shadow)]">
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm text-[var(--text)] hover:bg-[var(--bg-hover)]"
                >
                  <Upload size={15} />
                  Upload a file
                </button>
                <button
                  type="button"
                  onClick={() => setFilterOpen((v) => !v)}
                  className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-sm text-[var(--text)] hover:bg-[var(--bg-hover)]"
                >
                  <span className="flex items-center gap-2.5">
                    <FileText size={15} />
                    Filter documents
                  </span>
                  <span className="text-xs text-[var(--text-muted)]">
                    {selectedDocumentIds.length > 0
                      ? selectedDocumentIds.length
                      : "All"}
                  </span>
                </button>

                {filterOpen && (
                  <div className="mt-1 max-h-48 overflow-y-auto border-t border-[var(--border)] pt-1">
                    {readyDocuments.length === 0 ? (
                      <p className="px-3 py-2 text-xs text-[var(--text-muted)]">
                        No ready documents
                      </p>
                    ) : (
                      readyDocuments.map((doc) => {
                        const checked = selectedDocumentIds.includes(doc.id);
                        return (
                          <button
                            key={doc.id}
                            type="button"
                            onClick={() => onToggleDocument(doc.id)}
                            className="flex w-full items-center justify-between gap-2 rounded-xl px-3 py-1.5 text-xs text-[var(--text)] hover:bg-[var(--bg-hover)]"
                          >
                            <span className="truncate">{doc.file_name}</span>
                            {checked && (
                              <Check
                                size={13}
                                className="shrink-0 text-[var(--accent-blue)]"
                              />
                            )}
                          </button>
                        );
                      })
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        <textarea
          ref={textareaRef}
          dir="auto"
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder="Ask anything about your documents..."
          className="max-h-[200px] flex-1 resize-none overflow-y-auto bg-transparent py-1.5 text-sm leading-relaxed text-[var(--text)] placeholder-[var(--text-muted)] outline-none"
        />

        {isStreaming ? (
          <button
            type="button"
            onClick={onCancel}
            aria-label="Stop generating"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-fg)] transition hover:opacity-90"
          >
            <Square size={12} fill="currentColor" />
          </button>
        ) : (
          <button
            type="button"
            onClick={submit}
            disabled={!text.trim() || disabled}
            aria-label="Send message"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-fg)] transition hover:opacity-90 disabled:opacity-30"
          >
            <ArrowUp size={16} />
          </button>
        )}
      </div>
    </div>
  );
}
