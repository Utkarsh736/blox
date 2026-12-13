"""SQLAlchemy models for Blox.

The database is plain local SQLite protected by the data directory's
permissions. The keyring helpers are reserved for a future SQLCipher
migration; they are not applied to the current database.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, AsyncGenerator
from pathlib import Path

from sqlalchemy import (
    String, Text, Integer, Float, DateTime, ForeignKey, CheckConstraint, Index
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.ext.asyncio import (
    create_async_engine, AsyncSession, async_sessionmaker, AsyncEngine
)
from sqlalchemy.pool import StaticPool

from app.config import DB_PATH, DATA_DIR
import keyring
import secrets
import base64
import hashlib

SERVICE_NAME = "blox-local"
KEY_NAME = "db-key"


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), default="default")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    resumes: Mapped[list["Resume"]] = relationship(back_populates="profile")
    job_descriptions: Mapped[list["JobDescription"]] = relationship(back_populates="profile")
    sessions: Mapped[list["InterviewSession"]] = relationship(back_populates="profile")


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("resumes.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="base")  # base | tailored
    source_filename: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_format: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # pdf|docx|txt
    canonical_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="resumes")
    parent: Mapped[Optional["Resume"]] = relationship(remote_side=[id])

    __table_args__ = (
        CheckConstraint("kind IN ('base','tailored')", name="ck_resume_kind"),
    )


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    title: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    company: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text)
    parsed_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="job_descriptions")


class ResumeRun(Base):
    __tablename__ = "resume_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id"), index=True)
    jd_id: Mapped[Optional[int]] = mapped_column(ForeignKey("job_descriptions.id"), nullable=True)
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    match_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    output_resume_id: Mapped[Optional[int]] = mapped_column(ForeignKey("resumes.id"), nullable=True)
    provider_used: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    resume_id: Mapped[Optional[int]] = mapped_column(ForeignKey("resumes.id"), nullable=True)
    jd_id: Mapped[Optional[int]] = mapped_column(ForeignKey("job_descriptions.id"), nullable=True)
    round_type: Mapped[str] = mapped_column(String(32), default="technical")
    mode: Mapped[str] = mapped_column(String(16), default="text")
    status: Mapped[str] = mapped_column(String(32), default="setup")
    score_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    difficulty: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="sessions")
    messages: Mapped[list["Message"]] = relationship(back_populates="session", order_by="Message.created_at")

    __table_args__ = (
        CheckConstraint("round_type IN ('hr','technical','coding','system_design')", name="ck_round_type"),
        CheckConstraint("mode IN ('text','voice')", name="ck_mode"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("interview_sessions.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    audio_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    decision_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["InterviewSession"] = relationship(back_populates="messages")

    __table_args__ = (
        CheckConstraint("role IN ('interviewer','candidate','system')", name="ck_role"),
    )


class ApiUsage(Base):
    __tablename__ = "api_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(64))
    request_type: Mapped[str] = mapped_column(String(32), default="generate")
    tokens_in: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# Engine / session helpers
# ---------------------------------------------------------------------------

_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def _get_or_create_db_key() -> str:
    """Retrieve or generate a DB encryption key stored in the system keyring."""
    try:
        key = keyring.get_password(SERVICE_NAME, KEY_NAME)
        if key:
            return key
    except Exception:
        pass

    # Generate a strong random key
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    try:
        keyring.set_password(SERVICE_NAME, KEY_NAME, key)
    except Exception:
        # Fallback: write to a restricted file if keyring is unavailable
        key_file = DATA_DIR / ".dbkey"
        key_file.write_text(key, encoding="utf-8")
        try:
            import os
            os.chmod(key_file, 0o600)
        except Exception:
            pass
    return key


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        # Note: full SQLCipher requires pysqlcipher3 + system libs.
        # For broad compatibility on Ubuntu we use aiosqlite.
        # The key is still managed via keyring for future SQLCipher swap.
        url = f"sqlite+aiosqlite:///{DB_PATH}"
        _engine = create_async_engine(
            url,
            echo=False,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(), expire_on_commit=False, class_=AsyncSession
        )
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Create tables and ensure a default profile exists."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Ensure at least one profile
    from sqlalchemy import select
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(select(Profile).limit(1))
        if result.scalar_one_or_none() is None:
            session.add(Profile(name="default"))
            await session.commit()
