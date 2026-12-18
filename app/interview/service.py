"""Interviews in the database: start one, take one answer at a time, finish.

Unlike the role and candidate services, the functions here commit: each exchange is saved as soon
as it happens, so an interview can always continue from the last one.
"""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.candidates.schemas import CandidateProfile
from app.db.models import (
    CANDIDATE_STAGES,
    Candidate,
    CandidateChunk,
    Interview,
    Role,
    RoleRequirement,
    StageEvent,
    TrendPoint,
)
from app.db.models import Turn as TurnRow
from app.embeddings.base import Embedder
from app.interview.engine import InterviewEngine
from app.interview.state import (
    EMAIL,
    InterviewFinishedError,
    InterviewState,
    Line,
    RoleView,
    Turn,
)
from app.interview.trend import trend_scores
from app.llm.client import LLMClient
from app.roles.schemas import RoleCard

MAX_ROLES = 12
MAX_ANSWER_CHARS = 4000


class NoOpenRolesError(ValueError):
    """The recruiter has no open roles, so there is nothing to interview for."""


class InvalidAnswerError(ValueError):
    """The answer is empty or too long."""


class _NoModel:
    """Stands in for the model in start_interview: the opening line is fixed text."""

    async def parse(self, **kw):
        raise AssertionError("the opening must not call the model")


async def _role_views(db: AsyncSession, *where) -> list[RoleView]:
    roles = (await db.scalars(select(Role).where(*where).order_by(Role.id))).all()
    vecs: dict[UUID, list[list[float]]] = {r.id: [] for r in roles}
    rows = await db.execute(
        select(RoleRequirement.role_id, RoleRequirement.embedding).where(
            RoleRequirement.role_id.in_(vecs),
            RoleRequirement.kind == "must",
            RoleRequirement.embedding.is_not(None),
        )
    )
    for role_id, vec in rows:
        vecs[role_id].append(list(vec))
    return [
        RoleView(
            id=r.id,
            card=RoleCard.model_validate(r.card),
            client_name=r.client_name,
            is_public=r.is_public,
            must_have_vecs=vecs[r.id],
        )
        for r in roles
    ]


async def _chunk_vecs(db: AsyncSession, candidate_id: UUID) -> list[list[float]]:
    q = select(CandidateChunk.embedding).where(CandidateChunk.candidate_id == candidate_id)
    return [list(v) for v in await db.scalars(q)]


def _profile(candidate: Candidate) -> CandidateProfile:
    """The resume's profile, with the name and email the candidate gave elsewhere filled in."""
    empty = dict(
        name="", email=None, location=None, headline=None, jobs=[], skills=[], education=[]
    )
    profile = CandidateProfile.model_validate(candidate.profile or empty)
    return profile.model_copy(
        update={
            "name": candidate.name or profile.name,
            "email": candidate.email or profile.email,
        }
    )


def _advance_stage(db: AsyncSession, candidate: Candidate, to: str) -> None:
    """Move the candidate forward to a stage; never back from a later one."""
    if CANDIDATE_STAGES.index(candidate.stage) >= CANDIDATE_STAGES.index(to):
        return
    db.add(
        StageEvent(
            owner_id=candidate.owner_id,
            candidate_id=candidate.id,
            from_stage=candidate.stage,
            to_stage=to,
        )
    )
    candidate.stage = to


def _add_trend(db: AsyncSession, interview_id: UUID, n: int, trend: dict[UUID, float]) -> None:
    db.add_all(
        TrendPoint(interview_id=interview_id, role_id=role_id, turn_n=n, score=score)
        for role_id, score in trend.items()
    )


async def start_interview(
    db: AsyncSession,
    candidate_id: UUID,
    embedder: Embedder,
    mode: Literal["text", "voice"] = "text",
) -> tuple[Interview, Turn]:
    """Create the interview over the owner's open roles and save its first line. Commits."""
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise LookupError(f"no candidate {candidate_id}")
    roles = await _role_views(db, Role.owner_id == candidate.owner_id, Role.status == "open")
    if not roles:
        raise NoOpenRolesError("there are no open roles to interview for")
    chunks = await _chunk_vecs(db, candidate.id)
    if len(roles) > MAX_ROLES:
        trend = trend_scores({r.id: r.must_have_vecs for r in roles}, chunks)
        roles = sorted(roles, key=lambda r: trend[r.id], reverse=True)[:MAX_ROLES]

    started = datetime.now(UTC)
    engine = InterviewEngine(_NoModel(), embedder, roles, _profile(candidate), chunk_vecs=chunks)
    turn = await engine.opening()
    interview = Interview(
        candidate_id=candidate.id,
        mode=mode,
        status="in_progress",
        state=engine.state.model_dump(mode="json"),
        started_at=engine.state.started_at,
    )
    db.add(interview)
    await db.flush()
    db.add(
        TurnRow(
            interview_id=interview.id,
            n=1,
            speaker="interviewer",
            text=turn.text,
            phase=turn.phase,
            started_at=started,
            ended_at=datetime.now(UTC),
        )
    )
    _add_trend(db, interview.id, 0, engine.trend)
    _advance_stage(db, candidate, "interview_started")
    await db.commit()
    return interview, turn


async def run_turn(
    interview_id: UUID, text: str, *, db: AsyncSession, llm: LLMClient, embedder: Embedder
) -> Turn:
    """Take one answer: load the interview, run the engine, save the exchange. Commits.

    The interview row stays locked from load to commit, so simultaneous answers are taken one
    after the other.
    """
    if not text.strip():
        raise InvalidAnswerError("the answer is empty")
    if len(text) > MAX_ANSWER_CHARS:
        raise InvalidAnswerError(f"the answer is longer than {MAX_ANSWER_CHARS:,} characters")

    # FOR NO KEY UPDATE: the model client inserts an llm_calls row that references this interview
    # from its own transaction, and a plain FOR UPDATE would block that insert forever.
    interview = await db.scalar(
        select(Interview)
        .where(Interview.id == interview_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if interview is None:
        raise LookupError(f"no interview {interview_id}")
    if interview.status != "in_progress":
        raise InterviewFinishedError(f"this interview is {interview.status}")

    received = datetime.now(UTC)
    candidate = await db.get_one(Candidate, interview.candidate_id, populate_existing=True)
    state = InterviewState.model_validate(interview.state)
    rows = (
        await db.scalars(
            select(TurnRow).where(TurnRow.interview_id == interview.id).order_by(TurnRow.n)
        )
    ).all()
    engine = InterviewEngine(
        llm,
        embedder,
        await _role_views(db, Role.id.in_(state.role_ids)),
        _profile(candidate),
        state,
        chunk_vecs=await _chunk_vecs(db, candidate.id),
        history=[Line(speaker=r.speaker, text=r.text) for r in rows],
        interview_id=interview.id,
    )
    turn = await engine.respond(text)
    replied = datetime.now(UTC)

    last = rows[-1]
    answer = TurnRow(
        interview_id=interview.id,
        n=last.n + 1,
        speaker="candidate",
        text=text,
        phase=last.phase,  # the phase of the question it answers
        started_at=last.ended_at,
        ended_at=received,
    )
    reply = TurnRow(
        interview_id=interview.id,
        n=last.n + 2,
        speaker="interviewer",
        text=turn.text,
        phase=turn.phase,
        started_at=received,
        ended_at=replied,
    )
    db.add_all([answer, reply])
    await db.flush()
    if engine.answer_vec is not None:
        db.add(
            CandidateChunk(
                candidate_id=candidate.id,
                source="turn",
                turn_id=answer.id,
                text=text,
                embedding=engine.answer_vec,
            )
        )
        _add_trend(db, interview.id, answer.n, engine.trend)
    interview.state = engine.state.model_dump(mode="json")
    if turn.done:
        interview.status = "completed"
        interview.ended_at = replied
        _advance_stage(db, candidate, "interview_done")
        if not candidate.email and EMAIL in engine.state.facts:
            candidate.email = engine.state.facts[EMAIL]
    await db.commit()
    return turn
