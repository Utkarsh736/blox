"""Two-pass resume tailoring: draft then critique."""
from __future__ import annotations

from typing import Any, Optional
import orjson
from copy import deepcopy

from providers.router import get_provider
from .ingest import RESUME_JSON_SCHEMA, validate_resume_dict


async def tailor_resume(
    resume: dict[str, Any],
    jd: dict[str, Any],
    user_prompt: str = "",
    match: Optional[dict] = None,
) -> dict[str, Any]:
    """
    Draft a tailored resume JSON, then run a lightweight critique guardrail.
    Returns the new canonical resume dict (facts preserved).
    """
    system_draft = (
        "You are an expert resume writer. Rewrite the candidate's resume to better "
        "align with the job description. Rules:\n"
        "1. NEVER invent employers, dates, degrees, job titles, or skills the candidate does not have.\n"
        "2. You may rephrase bullets, reorder sections, and emphasize relevant experience.\n"
        "3. Integrate JD keywords naturally where truthful.\n"
        "4. Preserve all factual claims and dates.\n"
        "Return the full updated resume as JSON matching the schema."
    )
    context = {
        "resume": resume,
        "job_description": jd,
        "match_summary": match or {},
        "user_instructions": user_prompt or "Tailor for this role while staying truthful.",
    }
    user_draft = (
        "Context (JSON):\n"
        + orjson.dumps(context, option=orjson.OPT_INDENT_2).decode()[:14000]
        + "\n\nProduce the tailored resume JSON."
    )

    router = get_provider()
    draft_result = await router.generate(
        [
            {"role": "system", "content": system_draft},
            {"role": "user", "content": user_draft},
        ],
        schema=RESUME_JSON_SCHEMA,
        temperature=0.25,
        max_tokens=3500,
    )
    if not isinstance(draft_result.content, dict):
        return deepcopy(resume)
    try:
        tailored = validate_resume_dict(draft_result.content)
    except Exception:
        # A malformed draft must never replace the candidate's real resume.
        return deepcopy(resume)

    # Critique pass (guardrails)
    system_crit = (
        "You are a strict fact-checker for resume rewrites. Compare original vs tailored. "
        "Flag any invented employers, dates, degrees, or skills. "
        "Return JSON: {\"ok\": bool, \"issues\": [str], \"safe_resume\": <resume or null>}."
    )
    crit_schema = {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "issues": {"type": "array", "items": {"type": "string"}},
            "safe_resume": {"type": ["object", "null"]},
        },
        "required": ["ok", "issues"],
    }
    user_crit = (
        "Original resume:\n"
        + orjson.dumps(resume).decode()[:6000]
        + "\n\nTailored resume:\n"
        + orjson.dumps(tailored).decode()[:6000]
    )
    try:
        crit = await router.generate(
            [
                {"role": "system", "content": system_crit},
                {"role": "user", "content": user_crit},
            ],
            schema=crit_schema,
            temperature=0.0,
            max_tokens=2000,
        )
        if isinstance(crit.content, dict):
            if not crit.content.get("ok", True):
                # Prefer the safe_resume if provided, else fall back to original
                safe = crit.content.get("safe_resume")
                if isinstance(safe, dict) and safe:
                    try:
                        return validate_resume_dict(safe)
                    except Exception:
                        return deepcopy(resume)
                return deepcopy(resume)
    except Exception:
        pass  # keep draft on critique failure

    return tailored
