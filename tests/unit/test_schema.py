import random
import uuid
from datetime import UTC, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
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
