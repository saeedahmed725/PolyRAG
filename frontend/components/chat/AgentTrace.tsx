"use client";

import { ChevronDown, ChevronRight, FileSearch, Sparkles } from "lucide-react";
import React, { useState } from "react";
import type { AgentStep, ThinkingStep, ToolCallStep } from "@/lib/types";

interface AgentTraceProps {
  steps: AgentStep[];
  isStreaming?: boolean;
  liveThinking?: string;
  liveToolName?: string | null;
  liveToolQuery?: string | null;
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  return `${Math.round(ms / 1000)}s`;
}

export function AgentTrace({
  steps,
  isStreaming,
  liveThinking,
  liveToolName,
  liveToolQuery,
}: AgentTraceProps) {
  const [thinkingOpen, setThinkingOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);

  const thinkingSteps = steps.filter((s): s is ThinkingStep => s.type === "thinking");
  const toolSteps = steps.filter((s): s is ToolCallStep => s.type === "tool_call");

  const totalThinkingMs = thinkingSteps.reduce((acc, s) => acc + (s.duration_ms || 0), 0);
  const totalSources = toolSteps.reduce((acc, s) => acc + (s.sources_count || 0), 0);

  const hasThinking = thinkingSteps.length > 0 || Boolean(liveThinking);
  const hasTools = toolSteps.length > 0 || Boolean(liveToolName);

  if (!hasThinking && !hasTools) return null;

  return (
    <div className="mb-3 space-y-1.5 text-xs text-[var(--text-secondary)]">
      {hasThinking && (
        <div>
          <button
            type="button"
            onClick={() => setThinkingOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg py-1 transition hover:text-[var(--text)]"
          >
            <Sparkles size={13} className={isStreaming && liveThinking ? "animate-pulse" : ""} />
            <span>
              {liveThinking && isStreaming
                ? "Thinking..."
                : `Thought for ${formatDuration(totalThinkingMs)}`}
            </span>
            {thinkingOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          </button>
          {thinkingOpen && (
            <div
              dir="auto"
              className="mt-1 whitespace-pre-wrap rounded-xl border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-2 text-xs leading-relaxed text-[var(--text-secondary)]"
            >
              {thinkingSteps.map((s) => s.content).join("\n\n")}
              {liveThinking}
            </div>
          )}
        </div>
      )}

      {hasTools && (
        <div>
          <button
            type="button"
            onClick={() => setToolsOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg py-1 transition hover:text-[var(--text)]"
          >
            <FileSearch size={13} className={isStreaming && liveToolName ? "animate-pulse" : ""} />
            <span>
              {isStreaming && liveToolName
                ? `Searching documents${liveToolQuery ? ` for “${liveToolQuery}”` : ""}...`
                : `Searched documents · ${totalSources} ${totalSources === 1 ? "source" : "sources"}`}
            </span>
            {toolsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          </button>

          {(toolsOpen || (isStreaming && liveToolName)) && (
            <div className="mt-1 space-y-1 ps-5">
              {toolSteps.map((step, idx) => {
                const query =
                  typeof step.args?.query === "string" ? step.args.query : null;
                return (
                  <div
                    key={step.id || idx}
                    className="flex items-center justify-between gap-3 text-xs text-[var(--text-muted)]"
                  >
                    <span dir="auto" className="truncate">
                      {query
                        ? `Searched “${query}”`
                        : `Called ${step.name}`}
                    </span>
                    <span className="shrink-0">
                      {step.sources_count} {step.sources_count === 1 ? "source" : "sources"} ·{" "}
                      {formatDuration(step.duration_ms || 0)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
