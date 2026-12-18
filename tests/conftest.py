import asyncio
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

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


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """Create the test database if missing, then migrate it to head once per session."""
    url = get_settings().test_database_url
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
