"""Request-scoped Langfuse tracing helpers for LangGraph / Deep Agents.

Initializes the Langfuse client once via ``init_langfuse(settings)`` (never
mutating ``os.environ`` per request), creates a fresh request-scoped
``CallbackHandler`` per run, and reads ``user_id``/``workspace_id`` directly
from :class:`app.rag.chain.RetrievalContext`.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from app.core.config import Settings, get_settings

if TYPE_CHECKING:
    from app.rag.chain import RetrievalContext

_CLIENT: Any = None


def _is_configured(settings: Settings) -> bool:
    if not settings.langfuse_enabled:
        return False
    has_pub = bool(settings.langfuse_public_key or os.environ.get("LANGFUSE_PUBLIC_KEY"))
    has_sec = bool(settings.langfuse_secret_key or os.environ.get("LANGFUSE_SECRET_KEY"))
    return has_pub and has_sec


def init_langfuse(settings: Settings | None = None) -> Any | None:
    """Initialize and cache the process-wide Langfuse client when enabled."""
    global _CLIENT
    cfg = settings or get_settings()
    if not _is_configured(cfg):
        return None
    if _CLIENT is None:
        from langfuse import Langfuse

        _CLIENT = Langfuse(
            public_key=cfg.langfuse_public_key,
            secret_key=cfg.langfuse_secret_key,
            base_url=cfg.langfuse_base_url,
        )
    return _CLIENT


def build_langfuse_callback(settings: Settings | None = None) -> Any | None:
    """Create a fresh request-scoped Langfuse ``CallbackHandler`` when enabled."""
    cfg = settings or get_settings()
    if init_langfuse(cfg) is None:
        return None
    from langfuse.langchain import CallbackHandler

    return CallbackHandler(public_key=cfg.langfuse_public_key)


def build_agent_run_config(
    *,
    thread_id: str,
    context: RetrievalContext | None = None,
    settings: Settings | None = None,
    extra_metadata: dict[str, Any] | None = None,
    callbacks: list[Any] | None = None,
) -> dict[str, Any]:
    """Build LangGraph run config using ``RetrievalContext`` and callbacks."""
    cfg = settings or get_settings()
    metadata: dict[str, Any] = {
        "langfuse_session_id": thread_id,
        "alpha": cfg.hybrid_alpha,
        "reranker_enabled": cfg.reranker_enabled,
    }
    if context is not None:
        metadata["langfuse_user_id"] = context.user_id
        metadata["workspace_id"] = context.workspace_id
    if extra_metadata:
        metadata.update(extra_metadata)

    all_callbacks: list[Any] = list(callbacks) if callbacks else []
    langfuse_cb = build_langfuse_callback(cfg)
    if langfuse_cb is not None:
        all_callbacks.append(langfuse_cb)

    run_config: dict[str, Any] = {
        "configurable": {"thread_id": thread_id},
        "metadata": metadata,
    }
    if all_callbacks:
        run_config["callbacks"] = all_callbacks
    return run_config


def shutdown_langfuse() -> None:
    """Flush pending Langfuse traces and reset the cached client."""
    global _CLIENT
    if _CLIENT is not None:
        _CLIENT.flush()
        _CLIENT = None
