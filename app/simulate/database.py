"""A throwaway database for a simulation run, so that dev data is never touched."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url


class SimulationRefused(RuntimeError):
    """The run would touch the dev database."""


def _same(a: str, b: str) -> bool:
    x, y = make_url(a), make_url(b)
    return (x.host, x.port or 5432, x.database) == (y.host, y.port or 5432, y.database)


def check_not_dev(url: str, dev_url: str) -> None:
    if _same(url, dev_url):
        raise SimulationRefused(
            f"refusing to simulate in {make_url(url).database!r}: that is the dev database"
        )


def throwaway_url(dev_url: str, server_url: str) -> tuple[str, str]:
    """A fresh database name on the server of `server_url` (the test database's), and its URL."""
    check_not_dev(server_url, dev_url)
    name = f"interviewer_sim_{uuid.uuid4().hex[:8]}"
    url = make_url(server_url).set(database=name)
    check_not_dev(url.render_as_string(hide_password=False), dev_url)
    return url.render_as_string(hide_password=False), name


async def _admin(server_url: str) -> asyncpg.Connection:
    p = make_url(server_url)
    return await asyncpg.connect(
        user=p.username, password=p.password, host=p.host, port=p.port, database="postgres",
        timeout=5,
    )  # fmt: skip


@asynccontextmanager
async def throwaway_database(dev_url: str, server_url: str) -> AsyncIterator[str]:
    """Create and migrate a database, give its URL, and drop it afterwards, errors included."""
    url, name = throwaway_url(dev_url, server_url)
    admin = await _admin(server_url)
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        cfg = Config(str(Path(__file__).resolve().parent.parent.parent / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", url)
        await asyncio.to_thread(command.upgrade, cfg, "head")
        yield url
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()
