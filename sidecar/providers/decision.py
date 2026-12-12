"""Decision layer — typed, constrained outputs for interview routing.

Falls back to a small local/cloud model with JSON schema enforcement.
Optional Jev API can be plugged in later.
"""
from __future__ import annotations

from typing import Optional, Literal
from pydantic import BaseModel, Field
import orjson

from .router import get_provider
from .base import GenerateResult


class InterviewDecision(BaseModel):
    answer_quality: Literal["shallow", "adequate", "strong", "off_topic"] = "adequate"
    missing_dimensions: list[str] = Field(default_factory=list)
    follow_up_needed: bool = False
    follow_up_type: Literal["drill_down", "clarify", "counterexample", "none"] = "none"
    next_action: Literal["follow_up", "next_question", "end_round"] = "next_question"
    rationale: str = ""


DECISION_SCHEMA = InterviewDecision.model_json_schema()


async def decide_on_answer(
    question: str,
    answer: str,
    round_type: str,
    history_summary: str = "",
) -> InterviewDecision:
    """Return a structured routing decision for the interview state machine."""
    system = (
        "You are a precise interview evaluator. Given the question, candidate answer, "
        "and round type, produce a structured decision. Be strict but fair. "
        "Prefer follow-ups when the answer is shallow or missing key dimensions."
    )
    user = (
        f"Round type: {round_type}\n"
        f"Question: {question}\n"
        f"Candidate answer: {answer}\n"
        f"Recent context: {history_summary or 'none'}\n\n"
        "Evaluate and return the decision JSON."
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    router = get_provider()
    # Prefer smaller/faster models for decisions when possible
    result: GenerateResult = await router.generate(
        messages,
        schema=DECISION_SCHEMA,
        temperature=0.1,
        max_tokens=512,
    )

    if isinstance(result.content, dict):
        try:
            return InterviewDecision.model_validate(result.content)
        except Exception:
            pass
    # Fallback defaults
    return InterviewDecision(
        answer_quality="adequate",
        follow_up_needed=False,
        next_action="next_question",
        rationale="Could not parse decision; advancing.",
    )
