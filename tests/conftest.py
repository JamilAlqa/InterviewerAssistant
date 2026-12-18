import asyncio
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings


@pytest.fixture(autouse=True)
def _fresh_settings():
    """get_settings() is cached; give each test a fresh read of the environment."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


DB_HELP = (
    "Cannot reach the test database at {url}. Start Postgres with `docker compose up -d db` "
    "and run the tests again. ({err})"
)


async def _ensure_database(url: str) -> None:
    parsed = make_url(url)
    admin = await asyncpg.connect(
        user=parsed.username,
        password=parsed.password,
        host=parsed.host,
        port=parsed.port,
        database="postgres",
        timeout=5,
    )
    try:
        exists = await admin.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", parsed.database
        )
        if not exists:
            await admin.execute(f'CREATE DATABASE "{parsed.database}"')
    finally:
        await admin.close()


def check_databases_differ(database_url: str, test_database_url: str) -> None:
    """The suite drops and recreates every table; never let it touch the real database."""
    a, b = make_url(database_url), make_url(test_database_url)
    if (a.host, a.port or 5432, a.database) == (b.host, b.port or 5432, b.database):
        raise pytest.UsageError(
            f"DATABASE_URL and TEST_DATABASE_URL point to the same database ({a.database!r}). "
            "The tests wipe and rebuild the schema, so set TEST_DATABASE_URL to a separate "
            "database such as interviewer_test."
        )


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """Create the test database if missing, then migrate it to head once per session."""
    settings = get_settings()
    check_databases_differ(settings.database_url, settings.test_database_url)
    url = settings.test_database_url
    try:
        asyncio.run(_ensure_database(url))
    except (OSError, asyncpg.PostgresError, TimeoutError) as err:
        pytest.exit(
            DB_HELP.format(url=make_url(url).render_as_string(hide_password=True), err=err),
            returncode=1,
        )
    cfg = alembic_config(url)
    command.downgrade(cfg, "base")  # start from a clean schema every run
    command.upgrade(cfg, "head")
    return url


def alembic_config(url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest_asyncio.fixture
async def session(test_db_url: str) -> AsyncIterator[AsyncSession]:
    """A session inside an outer transaction that is rolled back after the test.

    Code under test may commit or roll back; those become savepoints of the outer transaction.
    """
    engine = create_async_engine(test_db_url)
    async with engine.connect() as conn:
        outer = await conn.begin()
        async with AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as s:
            yield s
        await outer.rollback()
    await engine.dispose()


@pytest_asyncio.fixture
async def committed_db(test_db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A sessionmaker whose sessions are real, separate connections that really commit.

    For tests where two connections must see or block each other. Everything is wiped afterwards.
    Do not combine with `session`: the wipe would wait for its open transaction.
    """
    engine = create_async_engine(test_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        # TRUNCATE skips the row trigger that protects turns.
        await conn.execute(text("TRUNCATE recruiters, llm_calls CASCADE"))
    await engine.dispose()
