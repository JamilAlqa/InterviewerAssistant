"""Database schema. Status-like fields are text with CHECK constraints, not Postgres enums."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

EMBEDDING_DIM = 1024

ROLE_STATUSES = ("draft", "open", "closed")
REQUIREMENT_KINDS = ("must", "nice")
CANDIDATE_STAGES = (
    "signed_up",
    "resume_in",
    "interview_started",
    "interview_done",
    "reviewed",
    "recruiter_call",
    "sent_to_manager",
)
INTERVIEW_MODES = ("voice", "text")
INTERVIEW_STATUSES = ("in_progress", "completed", "abandoned")
SCORING_STATUSES = ("pending", "running", "done", "failed")
PHASES = ("opening", "narrowing", "depth", "close", "done")
SPEAKERS = ("interviewer", "candidate")
VERDICTS = ("met", "unknown", "contradicted")
EVIDENCE_SOURCES = ("resume", "transcript")
PAY_FITS = ("within", "above", "below", "unknown")
CHUNK_SOURCES = ("resume", "turn")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _fk(target: str, *, nullable: bool = False, ondelete: str | None = "CASCADE", index=True):
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey(target, ondelete=ondelete),
        nullable=nullable,
        index=index,
    )


class Recruiter(Base):
    __tablename__ = "recruiters"

    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Session(Base):
    """A login session for a recruiter or, without a password, a candidate's link."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("num_nonnulls(recruiter_id, candidate_id) = 1", name="exactly_one_subject"),
    )

    id: Mapped[uuid.UUID] = _pk()
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    recruiter_id: Mapped[uuid.UUID | None] = _fk("recruiters.id", nullable=True)
    candidate_id: Mapped[uuid.UUID | None] = _fk("candidates.id", nullable=True)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = _fk("recruiters.id")
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    role_id: Mapped[uuid.UUID | None] = _fk("roles.id", nullable=True, ondelete="SET NULL")
    label: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (CheckConstraint(_in("status", ROLE_STATUSES), name="status_valid"),)

    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = _fk("recruiters.id")
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    title: Mapped[str] = mapped_column(Text)
    jd_text: Mapped[str] = mapped_column(Text)
    card: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    public_summary: Mapped[str | None] = mapped_column(Text)
    client_name: Mapped[str | None] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    pay_min: Mapped[int | None] = mapped_column(Integer)
    pay_max: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RoleRequirement(Base):
    __tablename__ = "role_requirements"
    __table_args__ = (CheckConstraint(_in("kind", REQUIREMENT_KINDS), name="kind_valid"),)

    id: Mapped[uuid.UUID] = _pk()
    role_id: Mapped[uuid.UUID] = _fk("roles.id")
    kind: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default="")
    keywords: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (CheckConstraint(_in("stage", CANDIDATE_STAGES), name="stage_valid"),)

    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = _fk("recruiters.id")
    invite_id: Mapped[uuid.UUID | None] = _fk("invites.id", nullable=True, ondelete="SET NULL")
    email: Mapped[str | None] = mapped_column(Text, index=True)
    name: Mapped[str | None] = mapped_column(Text)
    profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Flag comes only from the candidate's own statement; evidence is that statement.
    work_authorized: Mapped[bool | None] = mapped_column(Boolean)
    work_auth_evidence: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, server_default="signed_up")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[uuid.UUID] = _pk()
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    wording_version: Mapped[str] = mapped_column(Text)
    granted_at: Mapped[datetime] = _created()


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[uuid.UUID] = _pk()
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    s3_key: Mapped[str] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint(_in("mode", INTERVIEW_MODES), name="mode_valid"),
        CheckConstraint(_in("status", INTERVIEW_STATUSES), name="status_valid"),
        CheckConstraint(_in("scoring_status", SCORING_STATUSES), name="scoring_status_valid"),
    )

    id: Mapped[uuid.UUID] = _pk()
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    mode: Mapped[str] = mapped_column(Text, server_default="text")
    status: Mapped[str] = mapped_column(Text, server_default="in_progress")
    scoring_status: Mapped[str] = mapped_column(Text, server_default="pending")
    scoring_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    audio_key: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = _created()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    voice_seconds: Mapped[int] = mapped_column(Integer, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), server_default="0")


class Turn(Base):
    """Append-only: a trigger (see the first migration) blocks UPDATE and guards DELETE."""

    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint("interview_id", "n", name="uq_turns_interview_id_n"),
        CheckConstraint(_in("speaker", SPEAKERS), name="speaker_valid"),
        CheckConstraint(_in("phase", PHASES), name="phase_valid"),
    )

    id: Mapped[uuid.UUID] = _pk()
    interview_id: Mapped[uuid.UUID] = _fk("interviews.id", index=False)
    n: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    phase: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CandidateChunk(Base):
    __tablename__ = "candidate_chunks"
    __table_args__ = (
        CheckConstraint(_in("source", CHUNK_SOURCES), name="source_valid"),
        CheckConstraint(
            "(source = 'resume' AND resume_id IS NOT NULL AND turn_id IS NULL)"
            " OR (source = 'turn' AND turn_id IS NOT NULL AND resume_id IS NULL)",
            name="source_ref_matches",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    source: Mapped[str] = mapped_column(Text)
    resume_id: Mapped[uuid.UUID | None] = _fk("resumes.id", nullable=True)
    turn_id: Mapped[uuid.UUID | None] = _fk("turns.id", nullable=True)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))


class TrendPoint(Base):
    __tablename__ = "trend_points"

    id: Mapped[uuid.UUID] = _pk()
    interview_id: Mapped[uuid.UUID] = _fk("interviews.id")
    # Roles are closed, not deleted; deleting one must not erase history.
    role_id: Mapped[uuid.UUID] = _fk("roles.id", ondelete="RESTRICT")
    turn_n: Mapped[int] = mapped_column(Integer)  # 0 = after the resume
    score: Mapped[float] = mapped_column(Numeric(6, 5, asdecimal=False))
    created_at: Mapped[datetime] = _created()


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("interview_id", "role_id", name="uq_matches_interview_id_role_id"),
        CheckConstraint(_in("pay_fit", PAY_FITS), name="pay_fit_valid"),
    )

    id: Mapped[uuid.UUID] = _pk()
    interview_id: Mapped[uuid.UUID] = _fk("interviews.id", index=False)
    role_id: Mapped[uuid.UUID] = _fk("roles.id", ondelete="RESTRICT")
    score: Mapped[int] = mapped_column(Integer)
    rank: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text, server_default="")
    verify_on_call: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    pay_fit: Mapped[str] = mapped_column(Text, server_default="unknown")
    location_fit: Mapped[bool | None] = mapped_column(Boolean)
    needs_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = _created()


class MatchEvidence(Base):
    __tablename__ = "match_evidence"
    __table_args__ = (
        CheckConstraint(_in("verdict", VERDICTS), name="verdict_valid"),
        CheckConstraint(
            "source IS NULL OR " + _in("source", EVIDENCE_SOURCES), name="source_valid"
        ),
        # No quote, no credit: met and contradicted need a quote and where it came from.
        CheckConstraint(
            "verdict = 'unknown' OR (quote IS NOT NULL AND source IS NOT NULL)",
            name="claim_has_quote",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    match_id: Mapped[uuid.UUID] = _fk("matches.id")
    requirement_id: Mapped[uuid.UUID] = _fk("role_requirements.id")
    verdict: Mapped[str] = mapped_column(Text)
    quote: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(Text)
    turn_n: Mapped[int | None] = mapped_column(Integer)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = _fk("recruiters.id")
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class StageEvent(Base):
    __tablename__ = "stage_events"
    __table_args__ = (
        CheckConstraint(_in("to_stage", CANDIDATE_STAGES), name="to_stage_valid"),
        CheckConstraint(
            "from_stage IS NULL OR " + _in("from_stage", CANDIDATE_STAGES),
            name="from_stage_valid",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    owner_id: Mapped[uuid.UUID] = _fk("recruiters.id")
    candidate_id: Mapped[uuid.UUID] = _fk("candidates.id")
    from_stage: Mapped[str | None] = mapped_column(Text)
    to_stage: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class LLMCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = _pk()
    # Usage outlives the interview it was spent on.
    interview_id: Mapped[uuid.UUID | None] = _fk(
        "interviews.id", nullable=True, ondelete="SET NULL"
    )
    purpose: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    cache_creation_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer, server_default="0")
    stop_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
