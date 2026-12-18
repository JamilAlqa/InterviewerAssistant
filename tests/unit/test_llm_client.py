import uuid
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import LLMCall
from app.llm.client import (
    AnthropicLLM,
    FakeLLM,
    FakeScriptError,
    LLMConfigError,
    LLMError,
    LLMRefused,
    build_llm,
)


class Answer(BaseModel):
    reply: str


class Other(BaseModel):
    n: int


def _message(parsed, *, stop_reason="end_turn", **usage):
    u = dict(input_tokens=11, output_tokens=7, cache_read_input_tokens=5,
             cache_creation_input_tokens=3)  # fmt: skip
    u.update(usage)
    usage_ns = SimpleNamespace(**u)
    return SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason, usage=usage_ns)


class StubMessages:
    def __init__(self, outcome):
        self.outcome = outcome
        self.kwargs: dict = {}

    async def parse(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def _llm(outcome, sm, model="claude-test"):
    messages = StubMessages(outcome)
    llm = AnthropicLLM(model=model, sessionmaker=sm, client=SimpleNamespace(messages=messages))
    return llm, messages


@pytest.fixture
async def sm(test_db_url):
    engine = create_async_engine(test_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _rows(sm, purpose):
    async with sm() as s:
        return list((await s.scalars(select(LLMCall).where(LLMCall.purpose == purpose))).all())


def _purpose():
    return f"t-{uuid.uuid4()}"


async def _call(llm, purpose, **kw):
    return await llm.parse(
        purpose=purpose, system="sys", messages=[{"role": "user", "content": "hi"}],
        schema=Answer, **kw,
    )  # fmt: skip


async def test_parse_returns_schema_instance(sm):
    llm, stub = _llm(_message(Answer(reply="hello")), sm)
    out = await _call(llm, _purpose(), effort="medium")
    assert out == Answer(reply="hello")
    kw = stub.kwargs
    assert kw["model"] == "claude-test"
    assert kw["output_format"] is Answer
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["system"] == [
        {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}
    ]
    assert kw["messages"] == [{"role": "user", "content": "hi"}]
    assert kw["max_tokens"] >= 4096


async def test_call_is_logged_with_token_counts(sm):
    p = _purpose()
    llm, _ = _llm(_message(Answer(reply="x")), sm)
    await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert (row.input_tokens, row.output_tokens) == (11, 7)
    assert (row.cache_read_tokens, row.cache_creation_tokens) == (5, 3)
    assert row.model == "claude-test"
    assert row.stop_reason == "end_turn"
    assert row.duration_ms >= 0
    assert row.interview_id is None


async def test_refusal_raises_llm_refused_and_is_logged(sm):
    p = _purpose()
    llm, _ = _llm(_message(None, stop_reason="refusal"), sm)
    with pytest.raises(LLMRefused):
        await _call(llm, p)
    assert isinstance(LLMRefused("x"), LLMError)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "refusal"


async def test_cut_off_reply_raises_llm_error_and_is_logged(sm):
    p = _purpose()
    llm, _ = _llm(_message(None, stop_reason="max_tokens"), sm)
    with pytest.raises(LLMError, match="max_tokens"):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "max_tokens"


async def test_empty_parse_raises_llm_error(sm):
    p = _purpose()
    llm, _ = _llm(_message(None), sm)
    with pytest.raises(LLMError, match="no structured output"):
        await _call(llm, p)
    assert len(await _rows(sm, p)) == 1


async def test_api_error_is_logged_and_reraised(sm):
    p = _purpose()
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://x.test"))
    llm, _ = _llm(err, sm)
    with pytest.raises(anthropic.APIConnectionError):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "error:APIConnectionError"
    assert row.input_tokens == 0


async def test_logging_failure_does_not_break_the_call():
    def broken():
        raise RuntimeError("db down")

    llm, _ = _llm(_message(Answer(reply="ok")), broken)
    assert (await _call(llm, _purpose())).reply == "ok"


async def test_log_survives_callers_rollback(sm, session):
    """The row is written in its own transaction, not the caller's."""
    p = _purpose()
    llm, _ = _llm(_message(Answer(reply="x")), sm)
    await _call(llm, p)
    await session.rollback()
    assert len(await _rows(sm, p)) == 1


async def test_llm_calls_survives_interview_delete(session):
    from app.db.models import Candidate, Interview, Recruiter

    owner = Recruiter(email=f"{uuid.uuid4()}@x.test", password_hash="x")
    session.add(owner)
    await session.flush()
    cand = Candidate(owner_id=owner.id)
    session.add(cand)
    await session.flush()
    iv = Interview(candidate_id=cand.id)
    session.add(iv)
    await session.flush()
    call = LLMCall(interview_id=iv.id, purpose="p", model="m", cache_creation_tokens=9)
    session.add(call)
    await session.flush()
    await session.delete(iv)
    await session.flush()
    await session.refresh(call)
    assert call.interview_id is None and call.cache_creation_tokens == 9


async def test_fake_replays_in_order_and_records_calls():
    fake = FakeLLM([Answer(reply="a"), Answer(reply="b")])
    assert (await _call(fake, "p1", interview_id=None)).reply == "a"
    assert (await _call(fake, "p2")).reply == "b"
    assert [c["purpose"] for c in fake.calls] == ["p1", "p2"]
    assert fake.calls[0]["schema"] is Answer and fake.calls[0]["system"] == "sys"


async def test_fake_raises_scripted_exception():
    fake = FakeLLM([LLMRefused("no")])
    with pytest.raises(LLMRefused):
        await _call(fake, "p")


async def test_fake_script_exhausted_raises_clearly():
    fake = FakeLLM([])
    with pytest.raises(FakeScriptError, match="ran out"):
        await _call(fake, "p")


async def test_fake_schema_mismatch_raises_clearly():
    fake = FakeLLM([Other(n=1)])
    with pytest.raises(FakeScriptError, match="Answer.*Other"):
        await _call(fake, "p")


def test_build_llm_uses_model_for_kind(sm):
    s = Settings(_env_file=None, interview_model="m-int", scoring_model="m-sc", ingest_model="m-in")
    for kind, model in (("interview", "m-int"), ("scoring", "m-sc"), ("ingest", "m-in")):
        llm = build_llm(kind, sm, settings=s, client=object())
        assert isinstance(llm, AnthropicLLM) and llm.model == model


def test_build_llm_rejects_other_providers(sm):
    s = Settings(_env_file=None, llm_provider="bedrock")
    with pytest.raises(LLMConfigError, match="bedrock"):
        build_llm("interview", sm, settings=s)
