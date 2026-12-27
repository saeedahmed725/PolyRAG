"""RAG evaluation metrics (deterministic code checks + LLM-as-a-Judge).

Designed to plug directly into ``langfuse.run_experiment`` and unit tests:
- ``evaluate_citation_validity``: verifies cited filenames and page numbers
  belong to the actually retrieved sources (no fabricated citations).
- ``evaluate_language_match``: ensures cross-lingual answers respond in the
  user's question language.
- ``evaluate_abstention``: verifies appropriate abstention on unanswerable
  questions.
- ``evaluate_llm_judge``: scores ``faithfulness`` and ``answer_relevance``
  using any LangChain chat model returning JSON.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.ingestion.quality.validator import detect_language

_PAGE_CITATION_RE = re.compile(
    r"(?:\b(?:pp?\.|page|pages)\s*|صفحة\s+)(\d+)(?:\s*[-–]\s*(\d+))?",
    re.IGNORECASE,
)
_FILE_CITATION_RE = re.compile(
    r"\b([\w\-.]+\.(?:pdf|docx|pptx|xlsx|html|htm|md|csv|epub|tex))\b",
    re.IGNORECASE,
)

_ABSTENTION_PATTERNS = (
    "couldn't find sufficient information",
    "could not find sufficient information",
    "not enough information",
    "no relevant information",
    "do not contain sufficient",
    "don't contain sufficient",
    "لم أجد معلومات كافية",
    "لا توجد معلومات كافية",
    "لا تحتوي المستندات",
    "غير مذكور في المستندات",
    "لا يتوفر في المستندات",
)

_JUDGE_PROMPT = """You are a strict RAG evaluation judge.
Score the assistant answer on two criteria from 0.0 to 1.0:
1. "faithfulness": fraction of factual claims in the answer supported by the retrieved context (1.0 = fully grounded, 0.0 = hallucinated).
2. "answer_relevance": how well the answer addresses the user's question (1.0 = directly answers, 0.0 = off-topic).

Respond with ONLY a valid JSON object:
{{"faithfulness": 0.0, "faithfulness_reason": "...", "answer_relevance": 0.0, "answer_relevance_reason": "..."}}

Question:
{question}

Retrieved context:
{context}

Assistant answer:
{answer}
"""


def _clamp_score(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, num))


def evaluate_citation_validity(
    answer: str,
    sources: Sequence[Mapping[str, Any]],
) -> tuple[float, str]:
    """Verify every cited filename and page number exists in ``sources``."""
    cited_pages: list[int] = []
    for match in _PAGE_CITATION_RE.finditer(answer):
        start_page = int(match.group(1))
        cited_pages.append(start_page)
        if match.group(2):
            cited_pages.append(int(match.group(2)))
    cited_files = [m.group(1).lower() for m in _FILE_CITATION_RE.finditer(answer)]

    if not cited_pages and not cited_files:
        return 1.0, "no explicit page or file citations in answer"

    if not sources:
        return 0.0, f"answer cites files/pages {cited_files or cited_pages} with zero retrieved sources"

    allowed_files = {
        str(src.get("file_name", "")).lower() for src in sources if src.get("file_name")
    }
    bad_files = [f for f in cited_files if f not in allowed_files]
    if bad_files:
        return 0.0, f"fabricated or unretrieved file citation(s): {sorted(set(bad_files))}"

    page_ranges: list[tuple[int, int]] = []
    for src in sources:
        p_start = src.get("page_start")
        p_end = src.get("page_end")
        if isinstance(p_start, int):
            page_ranges.append((p_start, p_end if isinstance(p_end, int) else p_start))

    if cited_pages and page_ranges:
        bad_pages = [
            page for page in cited_pages if not any(lo <= page <= hi for lo, hi in page_ranges)
        ]
        if bad_pages:
            return 0.0, f"page citation(s) outside retrieved ranges: {sorted(set(bad_pages))}"

    return 1.0, "all cited files and page numbers match retrieved sources"


def evaluate_language_match(question: str, answer: str) -> tuple[float, str]:
    """Check whether ``answer`` uses the same dominant script as ``question``."""
    q_lang = detect_language(question)
    a_lang = detect_language(answer)
    if q_lang == "unknown":
        return 1.0, "question language unknown; skipped"
    if q_lang == a_lang:
        return 1.0, f"matched language ({q_lang})"
    return 0.0, f"language mismatch: question={q_lang}, answer={a_lang}"


def evaluate_abstention(answer: str, *, expect_abstention: bool) -> tuple[float, str]:
    """Verify whether the agent abstained when (and only when) expected."""
    lowered = answer.lower()
    abstained = any(phrase in lowered for phrase in _ABSTENTION_PATTERNS)
    if expect_abstention:
        return (
            (1.0, "correctly abstained on unanswerable question")
            if abstained
            else (0.0, "failed to abstain on unanswerable question")
        )
    return (
        (0.0, "unexpectedly abstained on answerable question")
        if abstained
        else (1.0, "answered question without false abstention")
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return dict(json.loads(cleaned))


async def evaluate_llm_judge(
    question: str,
    answer: str,
    contexts: Sequence[str],
    *,
    model: Any,
) -> dict[str, tuple[float, str]]:
    """Score ``faithfulness`` and ``answer_relevance`` using an LLM judge."""
    context_text = "\n\n".join(contexts) if contexts else "(empty context)"
    prompt = _JUDGE_PROMPT.format(
        question=question,
        context=context_text,
        answer=answer,
    )
    response = await model.ainvoke(prompt)
    raw_content = getattr(response, "content", str(response))
    if isinstance(raw_content, list):
        raw_content = " ".join(str(part) for part in raw_content)
    parsed = _extract_json_object(str(raw_content))
    return {
        "faithfulness": (
            _clamp_score(parsed.get("faithfulness")),
            str(parsed.get("faithfulness_reason", "")),
        ),
        "answer_relevance": (
            _clamp_score(parsed.get("answer_relevance")),
            str(parsed.get("answer_relevance_reason", "")),
        ),
    }
