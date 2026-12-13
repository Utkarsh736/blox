"""Resume & JD ingestion — local text extraction + structured LLM parse."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import logging
import orjson
from pydantic import BaseModel, Field, ValidationError

from providers.router import get_provider

logger = logging.getLogger("blox.pipeline")


# ---------- Schemas ----------
class ExperienceItem(BaseModel):
    company: str = ""
    title: str = ""
    dates: str = ""
    bullets: list[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    institution: str = ""
    degree: str = ""
    dates: str = ""
    details: str = ""


class ProjectItem(BaseModel):
    name: str = ""
    description: str = ""
    technologies: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)


class ResumeSchema(BaseModel):
    contact: dict[str, str] = Field(default_factory=dict)
    summary: str = ""
    experience: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)


class JDSchema(BaseModel):
    title: str = ""
    company: str = ""
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    seniority: str = ""


RESUME_JSON_SCHEMA = ResumeSchema.model_json_schema()
JD_JSON_SCHEMA = JDSchema.model_json_schema()

RESUME_CONTENT_FIELDS = ("contact", "summary", "experience", "education", "skills", "projects")
JD_CONTENT_FIELDS = (
    "title",
    "company",
    "required_skills",
    "preferred_skills",
    "responsibilities",
    "keywords",
    "seniority",
)


def validate_resume_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Validate LLM output; reject schema echoes or empty shells."""
    parsed = ResumeSchema.model_validate(data).model_dump()
    if not any(parsed.get(key) for key in RESUME_CONTENT_FIELDS):
        raise ValueError("LLM returned no usable resume fields")
    return parsed


def validate_jd_dict(data: dict[str, Any]) -> dict[str, Any]:
    parsed = JDSchema.model_validate(data).model_dump()
    if not any(parsed.get(key) for key in JD_CONTENT_FIELDS):
        raise ValueError("LLM returned no usable job-description fields")
    return parsed


# ---------- Text extraction ----------
def extract_text(path: Path | str) -> tuple[str, str]:
    """Return (raw_text, format). Supports pdf, docx, txt."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        text = "\n".join(page.get_text() for page in doc)
        doc.close()
        return text.strip(), "pdf"
    if suffix in (".docx", ".doc"):
        from docx import Document
        doc = Document(str(path))
        text = "\n".join(p.text for p in doc.paragraphs)
        return text.strip(), "docx"
    # plain text fallback
    text = path.read_text(encoding="utf-8", errors="replace")
    return text.strip(), "txt"


def extract_text_from_bytes(data: bytes, filename: str) -> tuple[str, str]:
    """In-memory extraction for uploaded files."""
    import tempfile
    suffix = Path(filename).suffix.lower() or ".txt"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        return extract_text(tmp_path)
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass


# ---------- Structured parsing ----------
async def parse_resume(raw_text: str) -> dict[str, Any]:
    """Use LLM to produce canonical resume JSON."""
    system = (
        "You are an expert resume parser. Extract structured information from the "
        "resume text. Preserve facts exactly — do not invent employers, dates, or skills. "
        "Return a JSON object matching the provided schema."
    )
    user = f"Resume text:\n\n{raw_text[:12000]}\n\nExtract the structured resume."
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    router = get_provider()
    result = await router.generate(
        messages,
        schema=RESUME_JSON_SCHEMA,
        temperature=0.1,
        max_tokens=3000,
    )
    if not isinstance(result.content, dict):
        raise ValueError("LLM did not return a JSON object for the resume")
    try:
        return validate_resume_dict(result.content)
    except (ValidationError, ValueError) as e:
        logger.warning("Resume parse output rejected: %s", e)
        raise ValueError("LLM returned an invalid resume structure") from e


async def parse_jd(raw_text: str) -> dict[str, Any]:
    """Use LLM to produce structured JD JSON."""
    system = (
        "You are an expert job description parser. Extract required skills, preferred "
        "skills, responsibilities, keywords, and seniority. Be precise."
    )
    user = f"Job description:\n\n{raw_text[:8000]}\n\nExtract the structured JD."
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    router = get_provider()
    result = await router.generate(
        messages,
        schema=JD_JSON_SCHEMA,
        temperature=0.1,
        max_tokens=2000,
    )
    if not isinstance(result.content, dict):
        raise ValueError("LLM did not return a JSON object for the job description")
    try:
        return validate_jd_dict(result.content)
    except (ValidationError, ValueError) as e:
        logger.warning("JD parse output rejected: %s", e)
        raise ValueError("LLM returned an invalid job-description structure") from e
