import random
import uuid
from datetime import UTC, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db import models
from app.db.base import Base

EXPECTED_TABLES = {
    "recruiters", "sessions", "invites", "roles", "role_requirements", "candidates", "consents",
    "resumes", "interviews", "turns", "candidate_chunks", "trend_points", "matches",
    "match_evidence", "notes", "stage_events", "llm_calls",
}  # fmt: skip


async def _interview(session: AsyncSession) -> uuid.UUID:
    owner = models.Recruiter(email=f"{uuid.uuid4()}@x.test", password_hash="x")
    session.add(owner)
    await session.flush()
    cand = models.Candidate(owner_id=owner.id)
    session.add(cand)
    await session.flush()
    iv = models.Interview(candidate_id=cand.id)
    session.add(iv)
    await session.flush()
    return iv.id


async def _turn(session: AsyncSession, interview_id: uuid.UUID, n: int) -> models.Turn:
    t = models.Turn(
        interview_id=interview_id,
        n=n,
        speaker="candidate",
        text="hello",
        phase="opening",
        started_at=datetime.now(UTC),
    )
    session.add(t)
    await session.flush()
    return t


async def test_migration_applies_cleanly(session: AsyncSession):
    names = await session.run_sync(lambda s: set(inspect(s.connection()).get_table_names()))
    assert EXPECTED_TABLES <= names
    ext = await session.scalar(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
    assert ext == 1


async def test_models_and_migration_agree(test_db_url: str):
    engine = create_async_engine(test_db_url)

    def diff(conn):
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)

    async with engine.connect() as conn:
        assert await conn.run_sync(diff) == []
    await engine.dispose()


async def test_vector_column_roundtrips_1024_floats(session: AsyncSession):
    owner = models.Recruiter(email="v@x.test", password_hash="x")
    session.add(owner)
    await session.flush()
    vec = [random.Random(1).uniform(-1, 1) for _ in range(1024)]
    role = models.Role(owner_id=owner.id, title="t", jd_text="jd", embedding=vec)
    session.add(role)
    await session.flush()
    session.expunge(role)
    role = await session.get(models.Role, role.id)
    assert len(role.embedding) == 1024
    assert list(role.embedding) == pytest.approx(vec, abs=1e-5)


async def test_turns_reject_update(session: AsyncSession):
    turn = await _turn(session, await _interview(session), 1)
    with pytest.raises(DBAPIError, match="append-only"):
        await session.execute(
            text("UPDATE turns SET text = 'edited' WHERE id = :i"), {"i": turn.id}
        )


async def test_turns_reject_delete_by_default(session: AsyncSession):
    turn = await _turn(session, await _interview(session), 1)
    with pytest.raises(DBAPIError, match="append-only"):
        await session.execute(text("DELETE FROM turns WHERE id = :i"), {"i": turn.id})


async def test_turns_delete_allowed_with_setting(session: AsyncSession):
    turn = await _turn(session, await _interview(session), 1)
    await session.execute(text("SET LOCAL app.allow_turn_delete = 'on'"))
    await session.execute(text("DELETE FROM turns WHERE id = :i"), {"i": turn.id})
    left = await session.scalar(text("SELECT count(*) FROM turns WHERE id = :i"), {"i": turn.id})
    assert left == 0


async def test_duplicate_turn_number_rejected(session: AsyncSession):
    iv = await _interview(session)
    await _turn(session, iv, 1)
    with pytest.raises(IntegrityError):
        await _turn(session, iv, 1)


# --- follow-up: delete rules, float scores, CHECK constraints, test-database guard ---


async def _owner(session: AsyncSession) -> models.Recruiter:
    owner = models.Recruiter(email=f"{uuid.uuid4()}@x.test", password_hash="x")
    session.add(owner)
    await session.flush()
    return owner


async def test_deleting_role_with_matches_is_restricted(session: AsyncSession):
    owner = await _owner(session)
    role = models.Role(owner_id=owner.id, title="t", jd_text="jd")
    session.add(role)
    iv = await _interview(session)
    await session.flush()
    session.add(models.Match(interview_id=iv, role_id=role.id, score=1, rank=1))
    await session.flush()
    with pytest.raises(IntegrityError):
        await session.execute(text("DELETE FROM roles WHERE id = :i"), {"i": role.id})


async def test_deleting_role_with_trend_points_is_restricted(session: AsyncSession):
    owner = await _owner(session)
    role = models.Role(owner_id=owner.id, title="t", jd_text="jd")
    session.add(role)
    iv = await _interview(session)
    await session.flush()
    session.add(models.TrendPoint(interview_id=iv, role_id=role.id, turn_n=0, score=0.5))
    await session.flush()
    with pytest.raises(IntegrityError):
        await session.execute(text("DELETE FROM roles WHERE id = :i"), {"i": role.id})


async def test_trend_score_reads_back_as_float(session: AsyncSession):
    owner = await _owner(session)
    role = models.Role(owner_id=owner.id, title="t", jd_text="jd")
    session.add(role)
    iv = await _interview(session)
    await session.flush()
    session.add(models.TrendPoint(interview_id=iv, role_id=role.id, turn_n=0, score=0.12345))
    await session.flush()
    session.expunge_all()
    got = await session.scalar(select(models.TrendPoint.score))
    assert isinstance(got, float)
    assert got == pytest.approx(0.12345)


async def _bad_insert(session: AsyncSession, obj) -> None:
    session.add(obj)
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_bad_candidate_stage_rejected(session: AsyncSession):
    owner = await _owner(session)
    await _bad_insert(session, models.Candidate(owner_id=owner.id, stage="hired"))


async def test_bad_turn_phase_rejected(session: AsyncSession):
    iv = await _interview(session)
    await _bad_insert(
        session,
        models.Turn(
            interview_id=iv, n=1, speaker="candidate", text="x", phase="chatting",
            started_at=datetime.now(UTC),
        ),
    )  # fmt: skip


async def test_bad_verdict_rejected(session: AsyncSession):
    match_id, req_id = await _match_and_requirement(session)
    await _bad_insert(
        session,
        models.MatchEvidence(match_id=match_id, requirement_id=req_id, verdict="maybe"),
    )


async def test_met_verdict_without_quote_rejected(session: AsyncSession):
    match_id, req_id = await _match_and_requirement(session)
    await _bad_insert(
        session,
        models.MatchEvidence(match_id=match_id, requirement_id=req_id, verdict="met"),
    )


async def test_met_verdict_with_quote_accepted(session: AsyncSession):
    match_id, req_id = await _match_and_requirement(session)
    session.add(
        models.MatchEvidence(
            match_id=match_id,
            requirement_id=req_id,
            verdict="met",
            quote="I use Python",
            source="resume",
        )  # fmt: skip
    )
    await session.flush()


async def _match_and_requirement(session: AsyncSession):
    owner = await _owner(session)
    role = models.Role(owner_id=owner.id, title="t", jd_text="jd")
    session.add(role)
    iv = await _interview(session)
    await session.flush()
    req = models.RoleRequirement(role_id=role.id, kind="must", label="Python")
    match = models.Match(interview_id=iv, role_id=role.id, score=0, rank=1)
    session.add_all([req, match])
    await session.flush()
    return match.id, req.id


async def test_turns_reject_update_even_with_delete_setting_on(session: AsyncSession):
    turn = await _turn(session, await _interview(session), 1)
    await session.execute(text("SET LOCAL app.allow_turn_delete = 'on'"))
    with pytest.raises(DBAPIError, match="append-only"):
        await session.execute(
            text("UPDATE turns SET text = 'edited' WHERE id = :i"), {"i": turn.id}
        )


async def test_candidate_delete_cascades_but_keeps_llm_calls(session: AsyncSession):
    iv_id = await _interview(session)
    await _turn(session, iv_id, 1)
    session.add(models.LLMCall(interview_id=iv_id, purpose="cascade-check", model="m"))
    await session.flush()
    cand_id = await session.scalar(
        select(models.Interview.candidate_id).where(models.Interview.id == iv_id)
    )
    await session.execute(text("SET LOCAL app.allow_turn_delete = 'on'"))
    await session.execute(text("DELETE FROM candidates WHERE id = :i"), {"i": cand_id})
    session.expunge_all()
    assert await session.scalar(select(func.count()).select_from(models.Interview)) == 0
    assert await session.scalar(select(func.count()).select_from(models.Turn)) == 0
    call = (
        await session.scalars(
            select(models.LLMCall).where(models.LLMCall.purpose == "cascade-check")
        )
    ).one()
    assert call.interview_id is None


def test_conftest_refuses_same_database_for_tests_and_app():
    from tests.conftest import check_databases_differ

    with pytest.raises(pytest.UsageError, match="same database"):
        check_databases_differ(
            "postgresql+asyncpg://u:p@h:5432/db", "postgresql+asyncpg://u:p@h/db"
        )
    check_databases_differ(
        "postgresql+asyncpg://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db_test"
    )
