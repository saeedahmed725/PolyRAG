"""Transport-agnostic LangGraph/DeepAgents event streaming and step recording.

Uses agent.astream(..., stream_mode=["messages", "updates"], subgraphs=True, version="v2")
and reads standard LangChain AIMessageChunk.content_blocks ('reasoning' and
'text') plus node updates (AIMessage.tool_calls and ToolMessage with
.artifact) directly - no synthetic or assumed stream envelopes.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage


@dataclass
class StreamSummary:
    """Aggregated output captured during streaming for DB persistence."""

    answer: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)


def _dedupe_sources(
    existing: list[dict[str, Any]],
    new_sources: list[dict[str, Any]],
) -> None:
    seen = {
        (item.get("chunk_id"), item.get("document_id"))
        for item in existing
    }
    for source in new_sources:
        key = (source.get("chunk_id"), source.get("document_id"))
        if key not in seen:
            seen.add(key)
            existing.append(source)


async def stream_agent_events(
    agent: Any,
    question: str,
    *,
    config: dict[str, Any] | None = None,
    thread_id: str | None = None,
    summary: StreamSummary | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Stream structured (event_name, payload) pairs from a Deep Agent run."""
    recorded = summary if summary is not None else StreamSummary()
    run_config = (
        config
        if config is not None
        else ({"configurable": {"thread_id": thread_id}} if thread_id else {})
    )
    payload_in = {"messages": [{"role": "user", "content": question}]}

    tool_starts: dict[str, tuple[str, dict[str, Any], float]] = {}
    reasoning_parts: list[str] = []
    reasoning_started_at: float | None = None

    def _flush_reasoning() -> dict[str, Any] | None:
        nonlocal reasoning_started_at
        if not reasoning_parts:
            return None
        content = "".join(reasoning_parts)
        thinking_duration_ms = (
            int((time.monotonic() - reasoning_started_at) * 1000)
            if reasoning_started_at is not None
            else 0
        )
        reasoning_parts.clear()
        reasoning_started_at = None
        thinking_step = {
            "type": "thinking",
            "content": content,
            "duration_ms": thinking_duration_ms,
        }
        recorded.steps.append(thinking_step)
        return thinking_step

    async for chunk in agent.astream(
        payload_in,
        config=run_config,
        stream_mode=["messages", "updates"],
        subgraphs=True,
        version="v2",
    ):
        if not isinstance(chunk, dict):
            continue
        chunk_type = chunk.get("type")
        data = chunk.get("data")
        ns = chunk.get("ns") or ()
        is_subagent = bool(ns)

        if chunk_type == "messages" and isinstance(data, tuple) and len(data) == 2:
            message, _metadata = data
            if is_subagent or not isinstance(message, AIMessageChunk):
                continue
            for block in getattr(message, "content_blocks", ()) or ():
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "reasoning":
                    text = str(block.get("reasoning", ""))
                    if text:
                        if reasoning_started_at is None:
                            reasoning_started_at = time.monotonic()
                        reasoning_parts.append(text)
                        yield "thinking", {"text": text}
                elif btype == "text":
                    text = str(block.get("text", ""))
                    if text:
                        flushed = _flush_reasoning()
                        if flushed is not None:
                            yield "thinking_done", flushed
                        recorded.answer += text
                        yield "token", {"text": text}

        elif chunk_type == "updates" and isinstance(data, dict):
            for node_update in data.values():
                if not isinstance(node_update, dict):
                    continue
                messages = node_update.get("messages")
                if not isinstance(messages, list):
                    continue
                for msg in messages:
                    if isinstance(msg, AIMessage) and msg.tool_calls:
                        flushed = _flush_reasoning()
                        if flushed is not None:
                            yield "thinking_done", flushed
                        for tc in msg.tool_calls:
                            call_id = str(tc.get("id") or "")
                            name = str(tc.get("name") or "")
                            args = dict(tc.get("args") or {})
                            if call_id:
                                tool_starts[call_id] = (name, args, time.monotonic())
                            yield "tool_start", {"id": call_id, "name": name, "args": args}
                    elif isinstance(msg, ToolMessage):
                        call_id = str(msg.tool_call_id or "")
                        started = tool_starts.pop(call_id, None)
                        name = str(msg.name or (started[0] if started else ""))
                        args = started[1] if started else {}
                        duration_ms = (
                            int((time.monotonic() - started[2]) * 1000) if started else 0
                        )
                        artifact = msg.artifact if isinstance(msg.artifact, list) else []
                        if artifact:
                            _dedupe_sources(recorded.sources, artifact)
                            yield "sources", {"sources": artifact}
                        step = {
                            "type": "tool_call",
                            "id": call_id,
                            "name": name,
                            "args": args,
                            "sources_count": len(artifact),
                            "duration_ms": duration_ms,
                        }
                        recorded.steps.append(step)
                        yield "tool_end", step

    flushed = _flush_reasoning()
    if flushed is not None:
        yield "thinking_done", flushed

    yield "done", {"steps": recorded.steps, "sources": recorded.sources}
