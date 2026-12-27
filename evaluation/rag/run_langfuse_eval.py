"""Run a PolyRAG evaluation experiment tracked in Langfuse.

Usage (from ``backend/``):
    uv run python ../evaluation/rag/run_langfuse_eval.py \
        --name raw-hybrid-baseline \
        --workspace-id <WORKSPACE_UUID> \
        --dataset ../evaluation/datasets/rag_golden_sample.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from langfuse import Evaluation, get_client

from app.core.config import get_settings
from app.rag.chain import RetrievalContext, build_chat_model, build_rag_agent
from app.rag.evaluators import (
    evaluate_abstention,
    evaluate_citation_validity,
    evaluate_language_match,
    evaluate_llm_judge,
)
from app.rag.observability import build_agent_run_config, init_langfuse, shutdown_langfuse
from app.rag.streaming import StreamSummary, stream_agent_events
from app.retrieval.retriever import HybridRetriever


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run PolyRAG Langfuse evaluation experiment.")
    parser.add_argument("--name", required=True, help="Experiment name in Langfuse.")
    parser.add_argument("--workspace-id", required=True, help="Target workspace ID.")
    parser.add_argument("--user-id", default="eval-user", help="User ID for Langfuse metadata.")
    parser.add_argument(
        "--dataset",
        default="../evaluation/datasets/rag_golden_sample.json",
        help="Path to JSON golden dataset.",
    )
    parser.add_argument("--alpha", type=float, default=None, help="Override hybrid alpha.")
    parser.add_argument(
        "--reranker",
        action="store_true",
        help="Enable optional BGE reranker for this experiment run.",
    )
    parser.add_argument(
        "--judge-model",
        default=None,
        help="Optional LLM judge model identifier (defaults to POLYRAG_LLM_MODEL).",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    settings = get_settings()
    if args.alpha is not None:
        settings = settings.model_copy(update={"hybrid_alpha": args.alpha})
    if args.reranker:
        settings = settings.model_copy(update={"reranker_enabled": True})

    dataset_items: list[dict[str, Any]] = json.loads(
        Path(args.dataset).read_text(encoding="utf-8")
    )
    context = RetrievalContext(workspace_id=args.workspace_id, user_id=args.user_id)
    retriever = HybridRetriever.from_settings(settings)
    agent = build_rag_agent(retriever=retriever, context=context, settings=settings)
    judge_model = build_chat_model(settings, model_override=args.judge_model)

    def _task(*, item: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        thread_id = f"eval-{args.name}-{item.get('id', 'item')}"
        run_config = build_agent_run_config(
            thread_id=thread_id,
            context=context,
            settings=settings,
        )
        summary = StreamSummary()

        async def _consume() -> None:
            async for _ in stream_agent_events(
                agent,
                item["input"],
                config=run_config,
                summary=summary,
            ):
                pass

        asyncio.run(_consume())
        return {
            "output": summary.answer,
            "sources": summary.sources,
            "contexts": [str(src.get("excerpt", "")) for src in summary.sources],
            "steps": summary.steps,
        }

    def _eval_citations(*, output: dict[str, Any], **kwargs: Any) -> Evaluation:
        score, reason = evaluate_citation_validity(output["output"], output["sources"])
        return Evaluation(name="citation_validity", value=score, comment=reason)

    def _eval_language(*, item: dict[str, Any], output: dict[str, Any], **kwargs: Any) -> Evaluation:
        score, reason = evaluate_language_match(item["input"], output["output"])
        return Evaluation(name="language_match", value=score, comment=reason)

    def _eval_abstention(*, item: dict[str, Any], output: dict[str, Any], **kwargs: Any) -> Evaluation:
        score, reason = evaluate_abstention(
            output["output"],
            expect_abstention=bool(item.get("expect_abstention", False)),
        )
        return Evaluation(name="abstention", value=score, comment=reason)

    def _eval_judge(*, item: dict[str, Any], output: dict[str, Any], **kwargs: Any) -> list[Evaluation]:
        scores = asyncio.run(
            evaluate_llm_judge(
                item["input"],
                output["output"],
                output["contexts"],
                model=judge_model,
            )
        )
        return [
            Evaluation(name=name, value=val, comment=reason)
            for name, (val, reason) in scores.items()
        ]

    try:
        client = init_langfuse(settings) or get_client()
        result = client.run_experiment(
            name=args.name,
            description=f"alpha={settings.hybrid_alpha}, reranker={settings.reranker_enabled}",
            data=dataset_items,
            task=_task,
            evaluators=[_eval_citations, _eval_language, _eval_abstention, _eval_judge],
        )
        print(result.format())
    finally:
        shutdown_langfuse()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
