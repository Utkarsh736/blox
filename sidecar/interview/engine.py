"""Interview state machine and question generation."""
from __future__ import annotations

from typing import Any, Optional
import orjson
from datetime import datetime, timezone

from providers.router import get_provider
from providers.decision import decide_on_answer, InterviewDecision
from db import crud
from sqlalchemy.ext.asyncio import AsyncSession


ROUND_GUIDANCE = {
    "hr": (
        "Ask behavioral questions anchored to specific resume bullets. "
        "Evaluate STAR structure, specificity, and ownership. "
        "Follow up on vague claims."
    ),
    "technical": (
        "Ask concept and reasoning questions relevant to the JD and resume. "
        "Probe depth of understanding and trade-offs."
    ),
    "coding": (
        "Present a clear coding problem with constraints. "
        "After the candidate submits code, review correctness, complexity, and edge cases. "
        "Do not execute code; static review only."
    ),
    "system_design": (
        "Pose an open-ended design prompt. Follow up on scaling, failure modes, "
        "data consistency, and trade-offs."
    ),
}


class InterviewEngine:
    def __init__(self, db: AsyncSession, session_id: int):
        self.db = db
        self.session_id = session_id
        self._session = None
        self._resume = None
        self._jd = None

    async def load(self):
        self._session = await crud.get_session_by_id(self.db, self.session_id)
        if not self._session:
            raise ValueError(f"Session {self.session_id} not found")
        if self._session.resume_id:
            self._resume = await crud.get_resume(self.db, self._session.resume_id)
        if self._session.jd_id:
            self._jd = await crud.get_jd(self.db, self._session.jd_id)
        return self._session

    async def start(self) -> dict[str, Any]:
        """Transition SETUP → QUESTION and generate the first question."""
        await self.load()
        if self._session.status not in ("setup", "ready"):
            raise ValueError(f"Cannot start from status={self._session.status}")

        # Generate first so a provider failure leaves the session in setup
        # state and the user can retry without getting stuck.
        question = await self._generate_question(is_first=True)

        from sqlalchemy import update
        from db.models import InterviewSession
        await self.db.execute(
            update(InterviewSession)
            .where(InterviewSession.id == self.session_id)
            .values(status="question", started_at=datetime.now(timezone.utc))
        )
        await crud.add_message(self.db, self.session_id, "interviewer", question)
        return {
            "status": "question",
            "message": {"role": "interviewer", "content": question},
        }

    async def submit_answer(self, answer: str) -> dict[str, Any]:
        """Process candidate answer → decision → next action."""
        await self.load()
        if self._session.status not in ("question", "follow_up", "listen"):
            raise ValueError(f"Cannot answer from status={self._session.status}")

        await crud.add_message(self.db, self.session_id, "candidate", answer)

        # Get last interviewer question
        messages = await crud.list_messages(self.db, self.session_id)
        last_q = next(
            (m.content for m in reversed(messages) if m.role == "interviewer"),
            "the previous question",
        )
        history = " | ".join(
            f"{m.role}: {m.content[:120]}" for m in messages[-6:]
        )

        decision = await decide_on_answer(
            question=last_q,
            answer=answer,
            round_type=self._session.round_type,
            history_summary=history,
        )
        decision_json = decision.model_dump_json()

        # Attach decision to the candidate message (update last one)
        # For simplicity we store it on a system note or keep in response
        await crud.add_message(
            self.db,
            self.session_id,
            "system",
            f"Decision: {decision.next_action}",
            decision_json=decision_json,
        )

        if decision.next_action == "end_round" or self._count_questions(messages) >= 6:
            return await self._finalize()

        if decision.follow_up_needed or decision.next_action == "follow_up":
            follow_up = await self._generate_follow_up(last_q, answer, decision)
            await crud.add_message(self.db, self.session_id, "interviewer", follow_up)
            from sqlalchemy import update
            from db.models import InterviewSession
            await self.db.execute(
                update(InterviewSession)
                .where(InterviewSession.id == self.session_id)
                .values(status="follow_up")
            )
            return {
                "status": "follow_up",
                "decision": decision.model_dump(),
                "message": {"role": "interviewer", "content": follow_up},
            }

        # next question
        question = await self._generate_question(is_first=False)
        await crud.add_message(self.db, self.session_id, "interviewer", question)
        from sqlalchemy import update
        from db.models import InterviewSession
        await self.db.execute(
            update(InterviewSession)
            .where(InterviewSession.id == self.session_id)
            .values(status="question")
        )
        return {
            "status": "question",
            "decision": decision.model_dump(),
            "message": {"role": "interviewer", "content": question},
        }

    async def end_and_score(self) -> dict[str, Any]:
        return await self._finalize()

    # ---- internals ----
    def _count_questions(self, messages) -> int:
        return sum(1 for m in messages if m.role == "interviewer")

    async def _generate_question(self, is_first: bool = False) -> str:
        resume_txt = ""
        if self._resume and self._resume.canonical_json:
            resume_txt = self._resume.canonical_json[:4000]
        elif self._resume and self._resume.raw_text:
            resume_txt = self._resume.raw_text[:3000]
        jd_txt = ""
        if self._jd:
            jd_txt = (self._jd.parsed_json or self._jd.raw_text or "")[:2500]

        guidance = ROUND_GUIDANCE.get(self._session.round_type, ROUND_GUIDANCE["technical"])
        difficulty = self._session.difficulty or "medium"

        system = (
            f"You are an experienced interviewer conducting a {self._session.round_type} round. "
            f"Difficulty: {difficulty}. {guidance} "
            "Ask one clear question only. Do not answer it yourself."
        )
        user = (
            f"{'This is the opening question.' if is_first else 'Ask the next question based on the role and resume.'}\n\n"
            f"Resume (excerpt):\n{resume_txt or 'Not provided'}\n\n"
            f"Job description (excerpt):\n{jd_txt or 'General role'}"
        )
        router = get_provider()
        result = await router.generate(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.5,
            max_tokens=400,
        )
        return str(result.content).strip()

    async def _generate_follow_up(
        self, question: str, answer: str, decision: InterviewDecision
    ) -> str:
        system = (
            "You are an adaptive interviewer. Generate a single follow-up question "
            "that digs into the weakness identified. Be concise and specific."
        )
        user = (
            f"Original question: {question}\n"
            f"Candidate answer: {answer}\n"
            f"Quality: {decision.answer_quality}\n"
            f"Missing: {decision.missing_dimensions}\n"
            f"Follow-up type: {decision.follow_up_type}"
        )
        router = get_provider()
        result = await router.generate(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.4,
            max_tokens=300,
        )
        return str(result.content).strip()

    async def _finalize(self) -> dict[str, Any]:
        messages = await crud.list_messages(self.db, self.session_id)
        transcript = "\n".join(f"{m.role.upper()}: {m.content}" for m in messages if m.role != "system")

        system = (
            "You are an interview coach. Score the transcript on these dimensions "
            "(0-10 each): structure, depth_correctness, specificity_evidence, communication_clarity. "
            "Also provide 3-5 actionable improvement bullets that reference specific turns. "
            "Return JSON: {scores: {structure, depth_correctness, specificity_evidence, communication_clarity}, "
            "overall: number, improvements: [str], summary: str}."
        )
        schema = {
            "type": "object",
            "properties": {
                "scores": {
                    "type": "object",
                    "properties": {
                        "structure": {"type": "number"},
                        "depth_correctness": {"type": "number"},
                        "specificity_evidence": {"type": "number"},
                        "communication_clarity": {"type": "number"},
                    },
                },
                "overall": {"type": "number"},
                "improvements": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
            "required": ["scores", "overall", "improvements", "summary"],
        }
        router = get_provider()
        result = await router.generate(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Transcript:\n{transcript[:10000]}"},
            ],
            schema=schema,
            temperature=0.2,
            max_tokens=1200,
        )
        score = result.content if isinstance(result.content, dict) else {
            "scores": {},
            "overall": 0,
            "improvements": [],
            "summary": "Scoring unavailable.",
        }
        score_json = orjson.dumps(score).decode()
        await crud.update_session_status(
            self.db, self.session_id, "completed", score_json=score_json, ended=True
        )
        return {
            "status": "completed",
            "score": score,
        }
