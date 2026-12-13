"""Deterministic match + gap analysis. Embeddings optional (CPU-friendly)."""
from __future__ import annotations

from typing import Any
import re
from difflib import SequenceMatcher

from providers.router import get_provider


def _normalize(s: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", s.lower())


def _fuzzy_ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


def skill_overlap(
    resume_skills: list[str],
    required: list[str],
    preferred: list[str],
    threshold: float = 0.72,
) -> dict[str, Any]:
    matched_required = []
    missing_required = []
    matched_preferred = []

    for req in required:
        best = max((_fuzzy_ratio(req, rs) for rs in resume_skills), default=0.0)
        if best >= threshold:
            matched_required.append(req)
        else:
            missing_required.append(req)

    for pref in preferred:
        best = max((_fuzzy_ratio(pref, rs) for rs in resume_skills), default=0.0)
        if best >= threshold:
            matched_preferred.append(pref)

    req_cov = len(matched_required) / max(len(required), 1)
    return {
        "matched_required": matched_required,
        "missing_required": missing_required,
        "matched_preferred": matched_preferred,
        "required_coverage": round(req_cov, 3),
        "overall_skill_score": round(
            0.7 * req_cov + 0.3 * (len(matched_preferred) / max(len(preferred), 1)), 3
        ),
    }


def extract_bullets(resume: dict) -> list[str]:
    bullets = []
    for exp in resume.get("experience", []) or []:
        if isinstance(exp, dict):
            bullets.extend(exp.get("bullets", []) or [])
    for proj in resume.get("projects", []) or []:
        if isinstance(proj, dict):
            bullets.extend(proj.get("bullets", []) or [])
    return [b for b in bullets if isinstance(b, str) and len(b.strip()) > 10]


async def compute_match(
    resume: dict[str, Any],
    jd: dict[str, Any],
) -> dict[str, Any]:
    """Return match_json with deterministic scores + optional LLM narrative."""
    resume_skills = [
        s for s in (resume.get("skills", []) or []) if isinstance(s, str)
    ]
    # also pull skills from experience titles / bullets if empty
    if not resume_skills:
        for exp in resume.get("experience", []) or []:
            if isinstance(exp, dict) and exp.get("title"):
                resume_skills.append(exp["title"])

    required = [s for s in (jd.get("required_skills", []) or []) if isinstance(s, str)]
    preferred = [s for s in (jd.get("preferred_skills", []) or []) if isinstance(s, str)]
    skill = skill_overlap(resume_skills, required, preferred)

    bullets = extract_bullets(resume)
    responsibilities = [
        r for r in (jd.get("responsibilities", []) or []) if isinstance(r, str)
    ]

    # Lightweight semantic proxy without heavy embeddings: keyword overlap
    def keyword_hits(text: str, keywords: list[str]) -> int:
        t = text.lower()
        return sum(1 for k in keywords if k.lower() in t)

    keywords = [
        k
        for k in (jd.get("keywords", []) or jd.get("required_skills", []) or [])
        if isinstance(k, str)
    ]
    scored_bullets = sorted(
        ((keyword_hits(b, keywords), b) for b in bullets),
        key=lambda x: -x[0],
    )
    strongest = [b for score, b in scored_bullets[:5] if score > 0]
    weakest = [b for score, b in scored_bullets[-3:] if score == 0] if scored_bullets else []

    overall = round(
        0.55 * skill["overall_skill_score"]
        + 0.25 * (len(strongest) / max(len(bullets), 1))
        + 0.20 * (1.0 if not skill["missing_required"] else 0.4),
        3,
    )

    match: dict[str, Any] = {
        "overall": overall,
        "required_skill_coverage": skill["required_coverage"],
        "semantic_alignment": round(len(strongest) / max(len(responsibilities), 1), 3),
        "matched_skills": skill["matched_required"] + skill["matched_preferred"],
        "missing_skills": skill["missing_required"],
        "strongest_bullets": strongest,
        "weak_bullets": weakest,
        "recommended_edits": [],
    }

    # Optional LLM narrative for gaps (cheap, short)
    if skill["missing_required"]:
        try:
            system = (
                "You are a career coach. Given missing skills and the resume context, "
                "suggest 2-4 concrete, honest ways the candidate could demonstrate or "
                "acquire evidence for those skills. Do not invent experience. "
                "Return a JSON list of short strings under key 'recommended_edits'."
            )
            user = (
                f"Missing required skills: {skill['missing_required']}\n"
                f"Resume summary: {resume.get('summary', '')[:500]}\n"
                f"Top experience: {[e.get('title') for e in resume.get('experience', [])[:3]]}"
            )
            schema = {
                "type": "object",
                "properties": {
                    "recommended_edits": {
                        "type": "array",
                        "items": {"type": "string"},
                    }
                },
                "required": ["recommended_edits"],
            }
            router = get_provider()
            result = await router.generate(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                schema=schema,
                temperature=0.3,
                max_tokens=600,
            )
            if isinstance(result.content, dict):
                match["recommended_edits"] = result.content.get("recommended_edits", [])
        except Exception:
            match["recommended_edits"] = [
                f"Consider adding evidence or projects related to: {', '.join(skill['missing_required'][:4])}"
            ]

    return match
