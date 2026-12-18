import uuid

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.models import LLMCall
from app.llm.client import AnthropicLLM

pytestmark = pytest.mark.live


class Echo(BaseModel):
    word: str


async def test_second_call_reads_cache(test_db_url):
    engine = create_async_engine(test_db_url)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    llm = AnthropicLLM(model=get_settings().interview_model, sessionmaker=sm)
    purpose = f"live-{uuid.uuid4()}"
    # Unique per run so the first call writes the cache; long enough to pass the minimum size.
    system = f"Run {uuid.uuid4()}. You repeat the word you are given.\n" + "\n".join(
        f"Rule {i}: When asked to repeat a word, answer with exactly that word and nothing more."
        for i in range(300)
    )
    for _ in range(2):
        out = await llm.parse(
            purpose=purpose, system=system, schema=Echo, effort="low",
            messages=[{"role": "user", "content": "Repeat the word: banana"}],
        )  # fmt: skip
        assert out.word.lower() == "banana"
    async with sm() as s:
        rows = list(
            (
                await s.scalars(
                    select(LLMCall).where(LLMCall.purpose == purpose).order_by(LLMCall.created_at)
                )
            ).all()
        )
    for r in rows:
        print(
            f"input={r.input_tokens} output={r.output_tokens} "
            f"cache_read={r.cache_read_tokens} cache_creation={r.cache_creation_tokens}"
        )
    await engine.dispose()
    assert len(rows) == 2
    assert rows[0].cache_creation_tokens > 0
    assert rows[1].cache_read_tokens > 0
