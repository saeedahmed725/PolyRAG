"""Deep Agent RAG builder with hybrid retrieval tool and scoped memory."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from langchain.chat_models import init_chat_model
from langchain_core.tools import BaseTool, tool

from app.core.config import Settings, get_settings
from app.rag.context_builder import build_citations, format_context_for_llm
from app.rag.prompts import RAG_SYSTEM_PROMPT
from app.retrieval.retriever import HybridRetriever

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievalContext:
    """Server-enforced scope injected into the RAG tool and memory namespace."""

    workspace_id: str
    user_id: str
    document_ids: tuple[str, ...] | None = None
    top_k: int | None = None


def build_search_documents_tool(
    retriever: HybridRetriever,
    context: RetrievalContext,
) -> BaseTool:
    """Create the ``search_documents`` tool scoped strictly to ``context``.

    ``workspace_id`` and ``document_ids`` are bound via closure so the LLM can
    never override or escape the authorized workspace scope.
    """

    @tool("search_documents", response_format="content_and_artifact")
    async def search_documents(query: str) -> tuple[str, list[dict[str, Any]]]:
        """Search the user's indexed documents using multilingual hybrid retrieval.

        Returns relevant passages with source numbers, document names, page
        numbers, and section headings.
        """
        started = time.monotonic()
        results = await retriever.aretrieve(
            query,
            workspace_id=context.workspace_id,
            document_ids=context.document_ids,
            top_k=context.top_k,
        )
        logger.info(
            "search_documents(query=%r) returned %d results in %dms",
            query,
            len(results),
            int((time.monotonic() - started) * 1000),
        )
        content = format_context_for_llm(results)
        artifact = [citation.to_dict() for citation in build_citations(results)]
        return content, artifact

    return search_documents


def make_composite_backend(
    *,
    user_id: str,
    workspace_id: str,
    store: Any = None,
) -> CompositeBackend:
    """Build a ``CompositeBackend`` combining ephemeral state and scoped memory.

    - Default paths use ``StateBackend`` (thread-scoped scratch files).
    - ``/memories/`` routes to ``StoreBackend`` backed by the LangGraph store,
      namespaced strictly to ``(user_id, workspace_id)``.
    """
    scoped_namespace = (user_id, workspace_id)
    return CompositeBackend(
        default=StateBackend(),
        routes={
            "/memories/": StoreBackend(
                namespace=lambda _runtime: scoped_namespace,
                store=store,
            )
        },
    )


def build_chat_model(
    settings: Settings,
    *,
    model_override: str | None = None,
) -> Any:
    """Instantiate a chat model via ``init_chat_model`` with optional endpoint overrides."""
    kwargs: dict[str, Any] = {
        "temperature": settings.llm_temperature,
        "timeout": 60.0,
        "max_retries": 2,
    }
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    if settings.llm_api_key:
        kwargs["api_key"] = settings.llm_api_key
    return init_chat_model(model_override or settings.llm_model, **kwargs)


def build_rag_agent(
    *,
    retriever: HybridRetriever,
    context: RetrievalContext,
    model: Any = None,
    checkpointer: Any = None,
    store: Any = None,
    settings: Settings | None = None,
    system_prompt: str = RAG_SYSTEM_PROMPT,
) -> Any:
    """Construct a LangChain Deep Agent configured for PolyRAG."""
    cfg = settings or get_settings()
    resolved_model = model if model is not None else build_chat_model(cfg)
    search_tool = build_search_documents_tool(retriever, context)
    backend = (
        make_composite_backend(
            user_id=context.user_id,
            workspace_id=context.workspace_id,
            store=store,
        )
        if store is not None
        else StateBackend()
    )
    return create_deep_agent(
        model=resolved_model,
        tools=[search_tool],
        system_prompt=system_prompt,
        checkpointer=checkpointer,
        store=store,
        backend=backend,
    )
