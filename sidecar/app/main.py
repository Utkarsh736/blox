"""Blox FastAPI sidecar — local-only, token-gated."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import Optional, Any
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException, Depends, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field
import orjson
import httpx

from app.config import (
    get_settings,
    generate_launch_token,
    write_runtime_info,
    clear_runtime_info,
    RESUMES_DIR,
    DATA_DIR,
)
from db.models import init_db, get_session_factory
from db import crud
from pipeline.ingest import extract_text_from_bytes, parse_resume, parse_jd
from pipeline.match import compute_match
from pipeline.rewrite import tailor_resume
from interview.engine import InterviewEngine
from providers.router import (
    get_provider,
    begin_usage_scope,
    reset_usage_scope,
    drain_usage,
    set_provider_selection,
    reset_provider_selection,
)
from sqlalchemy.ext.asyncio import AsyncSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger("blox")

# Global launch token set at startup
LAUNCH_TOKEN: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    global LAUNCH_TOKEN
    settings = get_settings()
    # run_sidecar() already generated a token and wrote it to the runtime
    # discovery file. Keep that exact token so the frontend can authenticate.
    if not LAUNCH_TOKEN:
        LAUNCH_TOKEN = settings.launch_token or generate_launch_token()
    await init_db()
    # Port is known after uvicorn binds; launcher writes runtime file.
    # For direct runs we still generate the token.
    logger.info("Blox sidecar ready. Token length=%d", len(LAUNCH_TOKEN))
    yield
    clear_runtime_info()
    logger.info("Blox sidecar shutdown.")


app = FastAPI(
    title="Blox Sidecar",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,  # no public docs in production local use
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "https://tauri.localhost",
    ],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?|tauri://localhost",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Auth middleware ----------
@app.middleware("http")
async def token_middleware(request: Request, call_next):
    # Browsers never attach custom headers to CORS preflight requests.
    if request.method == "OPTIONS":
        return await call_next(request)
    if request.url.path not in ("/health", "/"):
        token = request.headers.get("X-Blox-Token") or request.query_params.get("token")
        if not token or token != LAUNCH_TOKEN:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing launch token"},
            )
    provider_token = set_provider_selection(
        request.headers.get("X-Blox-Provider"),
        request.headers.get("X-Blox-Model"),
    )
    try:
        return await call_next(request)
    finally:
        reset_provider_selection(provider_token)


# ---------- Dependencies ----------
async def get_db():
    factory = get_session_factory()
    usage_token = begin_usage_scope()
    async with factory() as session:
        try:
            yield session
            for record in drain_usage():
                await crud.record_usage(session, **record)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            reset_usage_scope(usage_token)


def provider_error(exc: RuntimeError) -> HTTPException:
    """Turn a provider routing failure into an actionable local error."""
    logger.warning("LLM request failed: %s", exc)
    return HTTPException(
        status_code=503,
        detail=(
            "No LLM provider is available. Start Ollama (a pulled model is enough) "
            "or add GROQ_API_KEY, OPENROUTER_API_KEY, or GEMINI_API_KEY to sidecar/.env."
        ),
    )


# ---------- Health ----------
@app.get("/health")
async def health():
    return {"status": "ok", "app": "blox", "time": time.time()}


@app.get("/")
async def root():
    return {"app": "blox", "version": "0.1.0", "local_only": True}


# ---------- Schemas ----------
class TextIn(BaseModel):
    text: str


class TailorRequest(BaseModel):
    resume_id: int
    jd_id: int
    prompt: str = ""


class SessionCreate(BaseModel):
    resume_id: Optional[int] = None
    jd_id: Optional[int] = None
    round_type: str = "technical"
    mode: str = "text"
    difficulty: str = "medium"


class AnswerIn(BaseModel):
    content: str


# ---------- Resumes ----------
@app.get("/api/resumes")
async def list_resumes(db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    items = await crud.list_resumes(db, profile.id)
    return [
        {
            "id": r.id,
            "kind": r.kind,
            "source_filename": r.source_filename,
            "parent_id": r.parent_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "has_json": bool(r.canonical_json),
        }
        for r in items
    ]


@app.post("/api/resumes/upload")
async def upload_resume(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    profile = await crud.get_default_profile(db)
    data = await file.read()
    raw_text, fmt = extract_text_from_bytes(data, file.filename or "resume.txt")
    if not raw_text.strip():
        raise HTTPException(400, "Could not extract text from file")

    # Structured parse
    try:
        canonical = await parse_resume(raw_text)
        canonical_json = orjson.dumps(canonical).decode()
    except Exception as e:
        logger.warning("Resume parse failed: %s", e)
        canonical_json = None

    r = await crud.create_resume(
        db,
        profile.id,
        kind="base",
        source_filename=file.filename,
        source_format=fmt,
        canonical_json=canonical_json,
        raw_text=raw_text,
    )
    # Associate the private original with its database record for deletion.
    safe_name = Path(file.filename or "resume.txt").name
    (RESUMES_DIR / f"resume_{r.id}_{safe_name}").write_bytes(data)
    return {
        "id": r.id,
        "kind": r.kind,
        "source_filename": r.source_filename,
        "canonical": orjson.loads(canonical_json) if canonical_json else None,
    }


@app.post("/api/resumes/text")
async def resume_from_text(
    body: TextIn,
    db: AsyncSession = Depends(get_db),
):
    profile = await crud.get_default_profile(db)
    try:
        canonical = await parse_resume(body.text)
        canonical_json = orjson.dumps(canonical).decode()
    except Exception as e:
        logger.warning("Parse failed: %s", e)
        canonical_json = None
    r = await crud.create_resume(
        db,
        profile.id,
        kind="base",
        source_format="txt",
        canonical_json=canonical_json,
        raw_text=body.text,
    )
    return {"id": r.id, "canonical": orjson.loads(canonical_json) if canonical_json else None}


@app.get("/api/resumes/{resume_id}")
async def get_resume(resume_id: int, db: AsyncSession = Depends(get_db)):
    r = await crud.get_resume(db, resume_id)
    if not r:
        raise HTTPException(404, "Resume not found")
    return {
        "id": r.id,
        "kind": r.kind,
        "source_filename": r.source_filename,
        "canonical": orjson.loads(r.canonical_json) if r.canonical_json else None,
        "raw_text": r.raw_text,
        "parent_id": r.parent_id,
    }


@app.delete("/api/resumes/{resume_id}")
async def remove_resume(resume_id: int, db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    resume = await crud.get_resume(db, resume_id)
    if not resume or resume.profile_id != profile.id:
        raise HTTPException(404, "Resume not found")
    await crud.delete_resume(db, resume)
    for path in RESUMES_DIR.glob(f"resume_{resume_id}_*"):
        path.unlink(missing_ok=True)
    return {"ok": True}


# ---------- Job Descriptions ----------
@app.get("/api/jds")
async def list_jds(db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    items = await crud.list_jds(db, profile.id)
    return [
        {
            "id": j.id,
            "title": j.title,
            "company": j.company,
            "created_at": j.created_at.isoformat() if j.created_at else None,
        }
        for j in items
    ]


@app.post("/api/jds")
async def create_jd(
    body: TextIn,
    title: Optional[str] = None,
    company: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    profile = await crud.get_default_profile(db)
    try:
        parsed = await parse_jd(body.text)
        parsed_json = orjson.dumps(parsed).decode()
        title = title or parsed.get("title")
        company = company or parsed.get("company")
    except Exception as e:
        logger.warning("JD parse failed: %s", e)
        parsed_json = None
    j = await crud.create_jd(
        db, profile.id, body.text, title=title, company=company, parsed_json=parsed_json
    )
    return {
        "id": j.id,
        "title": j.title,
        "company": j.company,
        "parsed": orjson.loads(parsed_json) if parsed_json else None,
    }


@app.get("/api/jds/{jd_id}")
async def get_jd(jd_id: int, db: AsyncSession = Depends(get_db)):
    j = await crud.get_jd(db, jd_id)
    if not j:
        raise HTTPException(404, "JD not found")
    return {
        "id": j.id,
        "title": j.title,
        "company": j.company,
        "raw_text": j.raw_text,
        "parsed": orjson.loads(j.parsed_json) if j.parsed_json else None,
    }


@app.delete("/api/jds/{jd_id}")
async def remove_jd(jd_id: int, db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    jd = await crud.get_jd(db, jd_id)
    if not jd or jd.profile_id != profile.id:
        raise HTTPException(404, "Job description not found")
    await crud.delete_jd(db, jd)
    return {"ok": True}


# ---------- Match & Tailor ----------
@app.post("/api/match")
async def run_match(
    resume_id: int = Form(...),
    jd_id: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    r = await crud.get_resume(db, resume_id)
    j = await crud.get_jd(db, jd_id)
    if not r or not j:
        raise HTTPException(404, "Resume or JD not found")
    resume_data = orjson.loads(r.canonical_json) if r.canonical_json else {"raw": r.raw_text}
    jd_data = orjson.loads(j.parsed_json) if j.parsed_json else {"raw": j.raw_text}

    t0 = time.perf_counter()
    match = await compute_match(resume_data, jd_data)
    latency = int((time.perf_counter() - t0) * 1000)

    await crud.create_resume_run(
        db,
        resume_id=resume_id,
        jd_id=jd_id,
        match_json=orjson.dumps(match).decode(),
        latency_ms=latency,
    )
    return {"match": match, "latency_ms": latency}


@app.post("/api/tailor")
async def run_tailor(body: TailorRequest, db: AsyncSession = Depends(get_db)):
    r = await crud.get_resume(db, body.resume_id)
    j = await crud.get_jd(db, body.jd_id)
    if not r or not j:
        raise HTTPException(404, "Resume or JD not found")
    if not r.canonical_json:
        raise HTTPException(
            400, "Resume has no structured data yet; re-upload it or check your LLM provider."
        )
    resume_data = orjson.loads(r.canonical_json)
    jd_data = orjson.loads(j.parsed_json) if j.parsed_json else {"raw": j.raw_text}

    t0 = time.perf_counter()
    # First match
    match = await compute_match(resume_data, jd_data)
    try:
        tailored = await tailor_resume(resume_data, jd_data, body.prompt, match)
    except RuntimeError as e:
        raise provider_error(e) from e
    latency = int((time.perf_counter() - t0) * 1000)

    profile = await crud.get_default_profile(db)
    new_r = await crud.create_resume(
        db,
        profile.id,
        kind="tailored",
        parent_id=r.id,
        source_filename=r.source_filename,
        source_format=r.source_format,
        canonical_json=orjson.dumps(tailored).decode(),
        raw_text=None,
    )
    await crud.create_resume_run(
        db,
        resume_id=r.id,
        jd_id=j.id,
        prompt=body.prompt,
        match_json=orjson.dumps(match).decode(),
        output_resume_id=new_r.id,
        latency_ms=latency,
    )
    return {
        "resume_id": new_r.id,
        "match": match,
        "tailored": tailored,
        "latency_ms": latency,
    }


# ---------- Interview ----------
@app.get("/api/sessions")
async def list_sessions(db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    items = await crud.list_sessions(db, profile.id)
    return [
        {
            "id": s.id,
            "round_type": s.round_type,
            "mode": s.mode,
            "status": s.status,
            "difficulty": s.difficulty,
            "started_at": s.started_at.isoformat() if s.started_at else None,
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "has_score": bool(s.score_json),
        }
        for s in items
    ]


@app.post("/api/sessions")
async def create_session(body: SessionCreate, db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    s = await crud.create_session(
        db,
        profile.id,
        resume_id=body.resume_id,
        jd_id=body.jd_id,
        round_type=body.round_type,
        mode=body.mode,
        difficulty=body.difficulty,
    )
    return {"id": s.id, "status": s.status}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: int, db: AsyncSession = Depends(get_db)):
    s = await crud.get_session_by_id(db, session_id)
    if not s:
        raise HTTPException(404, "Session not found")
    messages = [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "decision": orjson.loads(m.decision_json) if m.decision_json else None,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in s.messages
    ]
    score = orjson.loads(s.score_json) if s.score_json else None
    return {
        "id": s.id,
        "round_type": s.round_type,
        "mode": s.mode,
        "status": s.status,
        "score": score,
        "messages": messages,
    }


@app.delete("/api/sessions/{session_id}")
async def remove_session(session_id: int, db: AsyncSession = Depends(get_db)):
    profile = await crud.get_default_profile(db)
    item = await crud.get_session_by_id(db, session_id)
    if not item or item.profile_id != profile.id:
        raise HTTPException(404, "Session not found")
    await crud.delete_session(db, item)
    return {"ok": True}


@app.post("/api/sessions/{session_id}/start")
async def start_session(session_id: int, db: AsyncSession = Depends(get_db)):
    engine = InterviewEngine(db, session_id)
    try:
        result = await engine.start()
        return result
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise provider_error(e) from e


@app.post("/api/sessions/{session_id}/answer")
async def answer_session(session_id: int, body: AnswerIn, db: AsyncSession = Depends(get_db)):
    engine = InterviewEngine(db, session_id)
    try:
        result = await engine.submit_answer(body.content)
        return result
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise provider_error(e) from e


@app.post("/api/sessions/{session_id}/end")
async def end_session(session_id: int, db: AsyncSession = Depends(get_db)):
    engine = InterviewEngine(db, session_id)
    try:
        result = await engine.end_and_score()
        return result
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise provider_error(e) from e


# ---------- Usage & Providers ----------
@app.get("/api/usage")
async def usage(db: AsyncSession = Depends(get_db)):
    return await crud.get_usage_summary(db)


@app.get("/api/providers")
async def providers_status():
    router = get_provider()
    status = []
    for p in router.providers:
        try:
            ok = await p.is_available()
        except Exception:
            ok = False
        if p.name == "ollama":
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    models = await p._installed_models(client)
            except Exception:
                models = []
            default_model = p.default_model
        else:
            models = [p.DEFAULT_MODEL, *getattr(p, "FALLBACK_MODELS", [])]
            default_model = p.DEFAULT_MODEL
        status.append({"name": p.name, "available": ok, "models": models, "default_model": default_model})
    return status


# ---------- Entry helper for launcher ----------
def run_sidecar(host: str = "127.0.0.1", port: int = 0):
    """Called by the Tauri launcher or CLI."""
    import uvicorn
    import socket

    settings = get_settings()
    global LAUNCH_TOKEN
    LAUNCH_TOKEN = settings.launch_token or generate_launch_token()

    if port == 0:
        with socket.socket() as s:
            s.bind((host, 0))
            port = s.getsockname()[1]

    write_runtime_info(port, LAUNCH_TOKEN)
    logger.info("Listening on %s:%d", host, port)
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        log_level="info",
        workers=1,
    )


if __name__ == "__main__":
    run_sidecar()
