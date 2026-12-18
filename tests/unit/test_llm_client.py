import asyncio
import json
import uuid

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


USAGE = {
    "input_tokens": 11,
    "output_tokens": 7,
    "cache_read_input_tokens": 5,
    "cache_creation_input_tokens": 3,
}


def _reply(text, *, stop_reason="end_turn"):
    return httpx.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": USAGE,
        },
    )


def _llm(outcome, sm, model="claude-test"):
    """A real AsyncAnthropic (real request building and response parsing) over a fake transport."""
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    client = anthropic.AsyncAnthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx.MockTransport(handler)),
    )
    return AnthropicLLM(model=model, sessionmaker=sm, client=client), seen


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
    llm, seen = _llm(_reply('{"reply": "hello"}'), sm)
    out = await _call(llm, _purpose(), effort="medium")
    assert out == Answer(reply="hello")
    (body,) = seen
    assert body["model"] == "claude-test"
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "reply" in body["output_config"]["format"]["schema"]["properties"]
    block = {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}
    assert body["system"] == [block]
    assert body["messages"] == [{"role": "user", "content": "hi"}]
    assert body["max_tokens"] >= 4096


async def test_call_is_logged_with_token_counts(sm):
    p = _purpose()
    llm, _ = _llm(_reply('{"reply": "x"}'), sm)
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
    llm, _ = _llm(_reply("", stop_reason="refusal"), sm)
    with pytest.raises(LLMRefused):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "refusal" and row.output_tokens == 7


async def test_refusal_with_partial_text_raises_llm_refused_with_usage(sm):
    p = _purpose()
    llm, _ = _llm(_reply("I can't help with", stop_reason="refusal"), sm)
    with pytest.raises(LLMRefused):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert (row.stop_reason, row.input_tokens, row.output_tokens) == ("refusal", 11, 7)


async def test_truncated_reply_raises_llm_error_with_usage(sm):
    p = _purpose()
    llm, _ = _llm(_reply('{"reply": "cut o', stop_reason="max_tokens"), sm)
    with pytest.raises(LLMError, match="max_tokens") as exc:
        await _call(llm, p)
    assert not isinstance(exc.value, LLMRefused)
    (row,) = await _rows(sm, p)
    assert (row.stop_reason, row.input_tokens, row.output_tokens) == ("max_tokens", 11, 7)


async def test_invalid_reply_on_normal_stop_raises_llm_error_with_usage(sm):
    p = _purpose()
    llm, _ = _llm(_reply('{"wrong": 1}'), sm)
    with pytest.raises(LLMError, match="did not match"):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert (row.stop_reason, row.output_tokens) == ("end_turn", 7)


async def test_empty_reply_raises_llm_error(sm):
    p = _purpose()
    llm, _ = _llm(_reply(""), sm)
    with pytest.raises(LLMError):
        await _call(llm, p)
    assert len(await _rows(sm, p)) == 1


@pytest.mark.parametrize("status", [500, 529])
async def test_http_error_becomes_llm_error_and_is_logged(sm, status):
    p = _purpose()
    err = {"type": "error", "error": {"type": "x", "message": "m"}}
    llm, _ = _llm(httpx.Response(status, json=err), sm)
    with pytest.raises(LLMError) as exc:
        await _call(llm, p)
    assert isinstance(exc.value.__cause__, anthropic.APIStatusError)
    (row,) = await _rows(sm, p)
    assert row.stop_reason.startswith("error:") and row.input_tokens == 0


async def test_connection_error_becomes_llm_error_and_is_logged(sm):
    p = _purpose()
    llm, _ = _llm(httpx.ConnectError("down"), sm)
    with pytest.raises(LLMError) as exc:
        await _call(llm, p)
    assert isinstance(exc.value.__cause__, anthropic.APIConnectionError)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "error:APIConnectionError"


async def test_auth_error_becomes_llm_error(sm):
    err = {"type": "error", "error": {"type": "authentication_error", "message": "bad"}}
    llm, _ = _llm(httpx.Response(401, json=err), sm)
    with pytest.raises(LLMError) as exc:
        await _call(llm, _purpose())
    assert isinstance(exc.value.__cause__, anthropic.AuthenticationError)


async def test_client_is_built_lazily_and_config_errors_are_llm_errors(sm, monkeypatch):
    def boom(*a, **k):
        raise anthropic.AnthropicError("no credentials")

    monkeypatch.setattr("app.llm.client.AsyncAnthropic", boom)
    p = _purpose()
    llm = AnthropicLLM(model="m", sessionmaker=sm)  # must not raise
    with pytest.raises(LLMError, match="no credentials"):
        await _call(llm, p)
    (row,) = await _rows(sm, p)
    assert row.stop_reason == "error:AnthropicError"


async def test_cancellation_propagates(sm):
    started = asyncio.Event()

    async def hang(request):
        started.set()
        await asyncio.Event().wait()

    client = anthropic.AsyncAnthropic(
        api_key="test",
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx.MockTransport(hang)),
    )
    llm = AnthropicLLM(model="m", sessionmaker=sm, client=client)
    task = asyncio.create_task(_call(llm, _purpose()))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_logging_failure_does_not_break_the_call():
    def broken():
        raise RuntimeError("db down")

    llm, _ = _llm(_reply('{"reply": "ok"}'), broken)
    assert (await _call(llm, _purpose())).reply == "ok"


async def test_log_survives_callers_rollback(sm, session):
    """The row is written in its own transaction, not the caller's."""
    p = _purpose()
    llm, _ = _llm(_reply('{"reply": "x"}'), sm)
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


async def test_deadline_covers_retries_and_is_logged(sm):
    calls = []

    async def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(529, json={"error": {"message": "busy"}})
        await asyncio.sleep(30)

    client = anthropic.AsyncAnthropic(
        api_key="test",
        max_retries=2,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx.MockTransport(handler)),
    )
    llm = AnthropicLLM(model="claude-test", sessionmaker=sm, client=client, deadline_s=1.5)
    purpose = _purpose()
    with pytest.raises(LLMError, match="1.5"):
        await asyncio.wait_for(_call(llm, purpose), 5)
    assert len(calls) == 2  # the retry ran inside the same deadline
    (row,) = await _rows(sm, purpose)
    assert row.stop_reason == "error:TimeoutError"


def test_only_the_interview_client_has_a_deadline(sm):
    made = {k: build_llm(k, sm, client=object()) for k in ("interview", "scoring", "ingest")}
    assert {k: v.deadline_s for k, v in made.items()} == {
        "interview": 20.0, "scoring": None, "ingest": None,
    }  # fmt: skip
