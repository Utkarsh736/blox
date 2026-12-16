"""Thin async CRUD helpers."""
from __future__ import annotations

from typing import Optional, Sequence
from sqlalchemy import select, update, delete
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    Profile, Resume, JobDescription, ResumeRun,
    InterviewSession, Message, ApiUsage
)


# ---------- Profile ----------
async def get_default_profile(session: AsyncSession) -> Profile:
    result = await session.execute(select(Profile).order_by(Profile.id).limit(1))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = Profile(name="default")
        session.add(profile)
        await session.flush()
    return profile


# ---------- Resumes ----------
async def create_resume(
    session: AsyncSession,
    profile_id: int,
    *,
    kind: str = "base",
    parent_id: Optional[int] = None,
    source_filename: Optional[str] = None,
    source_format: Optional[str] = None,
    canonical_json: Optional[str] = None,
    raw_text: Optional[str] = None,
) -> Resume:
    r = Resume(
        profile_id=profile_id,
        kind=kind,
        parent_id=parent_id,
        source_filename=source_filename,
        source_format=source_format,
        canonical_json=canonical_json,
        raw_text=raw_text,
    )
    session.add(r)
    await session.flush()
    return r


async def list_resumes(session: AsyncSession, profile_id: int) -> Sequence[Resume]:
    result = await session.execute(
        select(Resume).where(Resume.profile_id == profile_id).order_by(Resume.created_at.desc())
    )
    return result.scalars().all()


async def get_resume(session: AsyncSession, resume_id: int) -> Optional[Resume]:
    result = await session.execute(select(Resume).where(Resume.id == resume_id))
    return result.scalar_one_or_none()


async def delete_resume(session: AsyncSession, resume: Resume) -> None:
    ids = [resume.id]
    frontier = [resume.id]
    while True:
        result = await session.execute(select(Resume.id).where(Resume.parent_id.in_(frontier)))
        children = [row[0] for row in result.all()]
        if not children:
            break
        ids.extend(children)
        frontier = children
    await session.execute(delete(ResumeRun).where(
        (ResumeRun.resume_id.in_(ids)) | (ResumeRun.output_resume_id.in_(ids))
    ))
    await session.execute(update(InterviewSession).where(
        InterviewSession.resume_id.in_(ids)
    ).values(resume_id=None))
    await session.execute(delete(Resume).where(Resume.id.in_(ids)))


# ---------- Job Descriptions ----------
async def create_jd(
    session: AsyncSession,
    profile_id: int,
    raw_text: str,
    *,
    title: Optional[str] = None,
    company: Optional[str] = None,
    parsed_json: Optional[str] = None,
) -> JobDescription:
    jd = JobDescription(
        profile_id=profile_id,
        title=title,
        company=company,
        raw_text=raw_text,
        parsed_json=parsed_json,
    )
    session.add(jd)
    await session.flush()
    return jd


async def list_jds(session: AsyncSession, profile_id: int) -> Sequence[JobDescription]:
    result = await session.execute(
        select(JobDescription).where(JobDescription.profile_id == profile_id).order_by(JobDescription.created_at.desc())
    )
    return result.scalars().all()


async def get_jd(session: AsyncSession, jd_id: int) -> Optional[JobDescription]:
    result = await session.execute(select(JobDescription).where(JobDescription.id == jd_id))
    return result.scalar_one_or_none()


async def delete_jd(session: AsyncSession, jd: JobDescription) -> None:
    await session.execute(delete(ResumeRun).where(ResumeRun.jd_id == jd.id))
    await session.execute(update(InterviewSession).where(
        InterviewSession.jd_id == jd.id
    ).values(jd_id=None))
    await session.delete(jd)


# ---------- Resume Runs ----------
async def create_resume_run(
    session: AsyncSession,
    resume_id: int,
    *,
    jd_id: Optional[int] = None,
    prompt: Optional[str] = None,
    match_json: Optional[str] = None,
    output_resume_id: Optional[int] = None,
    provider_used: Optional[str] = None,
    latency_ms: Optional[int] = None,
) -> ResumeRun:
    run = ResumeRun(
        resume_id=resume_id,
        jd_id=jd_id,
        prompt=prompt,
        match_json=match_json,
        output_resume_id=output_resume_id,
        provider_used=provider_used,
        latency_ms=latency_ms,
    )
    session.add(run)
    await session.flush()
    return run


# ---------- Interview Sessions ----------
async def create_session(
    session: AsyncSession,
    profile_id: int,
    *,
    resume_id: Optional[int] = None,
    jd_id: Optional[int] = None,
    round_type: str = "technical",
    mode: str = "text",
    difficulty: Optional[str] = "medium",
) -> InterviewSession:
    s = InterviewSession(
        profile_id=profile_id,
        resume_id=resume_id,
        jd_id=jd_id,
        round_type=round_type,
        mode=mode,
        status="setup",
        difficulty=difficulty,
    )
    session.add(s)
    await session.flush()
    return s


async def get_session_by_id(session: AsyncSession, session_id: int) -> Optional[InterviewSession]:
    result = await session.execute(
        select(InterviewSession)
        .options(selectinload(InterviewSession.messages))
        .where(InterviewSession.id == session_id)
    )
    return result.scalar_one_or_none()


async def delete_session(session: AsyncSession, item: InterviewSession) -> None:
    await session.execute(delete(Message).where(Message.session_id == item.id))
    await session.delete(item)


async def list_sessions(session: AsyncSession, profile_id: int, limit: int = 50) -> Sequence[InterviewSession]:
    result = await session.execute(
        select(InterviewSession)
        .where(InterviewSession.profile_id == profile_id)
        .order_by(InterviewSession.created_at.desc())
        .limit(limit)
    )
    return result.scalars().all()


async def update_session_status(
    session: AsyncSession,
    session_id: int,
    status: str,
    *,
    score_json: Optional[str] = None,
    ended: bool = False,
) -> None:
    values = {"status": status}
    if score_json is not None:
        values["score_json"] = score_json
    if ended:
        from datetime import datetime, timezone
        values["ended_at"] = datetime.now(timezone.utc)
    await session.execute(
        update(InterviewSession).where(InterviewSession.id == session_id).values(**values)
    )


# ---------- Messages ----------
async def add_message(
    session: AsyncSession,
    session_id: int,
    role: str,
    content: str,
    *,
    audio_path: Optional[str] = None,
    decision_json: Optional[str] = None,
) -> Message:
    m = Message(
        session_id=session_id,
        role=role,
        content=content,
        audio_path=audio_path,
        decision_json=decision_json,
    )
    session.add(m)
    await session.flush()
    return m


async def list_messages(session: AsyncSession, session_id: int) -> Sequence[Message]:
    result = await session.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at)
    )
    return result.scalars().all()


# ---------- API Usage ----------
async def record_usage(
    session: AsyncSession,
    provider: str,
    model: str,
    request_type: str = "generate",
    tokens_in: Optional[int] = None,
    tokens_out: Optional[int] = None,
) -> ApiUsage:
    u = ApiUsage(
        provider=provider,
        model=model,
        request_type=request_type,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )
    session.add(u)
    await session.flush()
    return u


async def get_usage_summary(session: AsyncSession, days: int = 30) -> list[dict]:
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import func
    since = datetime.now(timezone.utc) - timedelta(days=days)
    result = await session.execute(
        select(
            ApiUsage.provider,
            ApiUsage.model,
            func.count().label("calls"),
            func.coalesce(func.sum(ApiUsage.tokens_in), 0).label("tokens_in"),
            func.coalesce(func.sum(ApiUsage.tokens_out), 0).label("tokens_out"),
        )
        .where(ApiUsage.created_at >= since)
        .group_by(ApiUsage.provider, ApiUsage.model)
    )
    rows = result.all()
    return [
        {
            "provider": r.provider,
            "model": r.model,
            "calls": r.calls,
            "tokens_in": r.tokens_in,
            "tokens_out": r.tokens_out,
        }
        for r in rows
    ]
