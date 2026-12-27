from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.rag.chain import RetrievalContext
from app.rag.evaluators import (
    evaluate_abstention,
    evaluate_citation_validity,
    evaluate_language_match,
    evaluate_llm_judge,
)
from app.rag.observability import build_agent_run_config, shutdown_langfuse


def test_build_agent_run_config_disabled() -> None:
    cfg = Settings(langfuse_enabled=False)
    run_cfg = build_agent_run_config(
        thread_id="conv-1",
        context=RetrievalContext(workspace_id="ws-1", user_id="user-1"),
        settings=cfg,
    )
    assert run_cfg["configurable"]["thread_id"] == "conv-1"
    assert run_cfg["metadata"]["langfuse_session_id"] == "conv-1"
    assert run_cfg["metadata"]["langfuse_user_id"] == "user-1"
    assert run_cfg["metadata"]["workspace_id"] == "ws-1"
    assert "callbacks" not in run_cfg


def test_build_agent_run_config_enabled_attaches_handler_without_env_mutation() -> None:
    cfg = Settings(
        langfuse_enabled=True,
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
    )
    fake_client = MagicMock()
    fake_handler = MagicMock()
    with (
        patch("langfuse.Langfuse", return_value=fake_client) as client_cls,
        patch("langfuse.langchain.CallbackHandler", return_value=fake_handler) as handler_cls,
    ):
        run_cfg = build_agent_run_config(
            thread_id="conv-2",
            context=RetrievalContext(workspace_id="ws-2", user_id="user-2"),
            settings=cfg,
        )
        client_cls.assert_called_once_with(
            public_key="pk-test",
            secret_key="sk-test",
            base_url="https://cloud.langfuse.com",
        )
        handler_cls.assert_called_once_with(public_key="pk-test")
        assert run_cfg["callbacks"] == [fake_handler]
        shutdown_langfuse()
        fake_client.flush.assert_called_once()


def test_evaluate_citation_validity() -> None:
    sources = [{"file_name": "policy.pdf", "page_start": 4, "page_end": 5}]
    assert evaluate_citation_validity("See policy.pdf (p. 4).", sources)[0] == 1.0
    assert evaluate_citation_validity("See policy.pdf (pp. 4-5).", sources)[0] == 1.0
    assert evaluate_citation_validity("See policy.pdf (p. 9).", sources)[0] == 0.0
    assert evaluate_citation_validity("See fake.pdf (p. 4).", sources)[0] == 0.0
    assert evaluate_citation_validity("General answer with no citations.", sources)[0] == 1.0


def test_evaluate_language_match() -> None:
    assert evaluate_language_match("ما هي السياسة؟", "تسمح السياسة بـ 21 يومًا.")[0] == 1.0
    assert evaluate_language_match("What is the policy?", "Annual leave is 21 days.")[0] == 1.0
    assert evaluate_language_match("ما هي السياسة؟", "Annual leave is 21 days.")[0] == 0.0


def test_evaluate_abstention() -> None:
    assert (
        evaluate_abstention(
            "I couldn't find sufficient information in the selected documents.",
            expect_abstention=True,
        )[0]
        == 1.0
    )
    assert (
        evaluate_abstention(
            "لم أجد معلومات كافية في المستندات المحددة.",
            expect_abstention=True,
        )[0]
        == 1.0
    )
    assert evaluate_abstention("The stock price will be $500.", expect_abstention=True)[0] == 0.0
    assert evaluate_abstention("Annual leave is 21 days.", expect_abstention=False)[0] == 1.0


@pytest.mark.asyncio
async def test_evaluate_llm_judge() -> None:
    fake_response = MagicMock()
    fake_response.content = (
        '{"faithfulness": 0.9, "faithfulness_reason": "grounded", '
        '"answer_relevance": 1.2, "answer_relevance_reason": "direct"}'
    )
    fake_model = MagicMock()
    fake_model.ainvoke = AsyncMock(return_value=fake_response)

    scores = await evaluate_llm_judge(
        "What is annual leave?",
        "21 days.",
        ["Employees get 21 days annual leave."],
        model=fake_model,
    )
    assert scores["faithfulness"][0] == pytest.approx(0.9)
    assert scores["answer_relevance"][0] == pytest.approx(1.0)  # clamped
