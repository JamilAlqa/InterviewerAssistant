"""Nothing a candidate said may reach a log: not through a model's reply, not through an error.

The errors here are real ones: replies that pydantic refuses, and constraints of the database.
"""

import logging
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Turn as TurnRow
from app.embeddings.fake import FakeEmbedder
from app.interview.service import run_turn, start_interview
from app.interview.state import DropRole, TurnDecision
from app.llm.client import FakeLLM, LLMError
from app.logs import without_messages
from app.matching.claims import read_words
from app.matching.scoring import ScoringFailedError, score_interview
from tests.unit.interview_helpers import decision
from tests.unit.scoring_helpers import make_world
from tests.unit.test_engine import make, state_in, views
from tests.unit.test_interview_service import seed
from tests.unit.test_llm_client import _llm, _purpose, _reply

SAID = "my marzipan visa runs out in May"
BAD_REPLIES = pytest.mark.parametrize(
    "reply",
    [f'{{"reply": ["{SAID}"], "judgments": "{SAID}", "readings": "{SAID}"}}',  # wrong types
     f'{{"reply": "{SAID}'],  # not JSON
)  # fmt: skip


@pytest.fixture
async def sm(test_db_url):
    engine = create_async_engine(test_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def logged(caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    return caplog


# --- what a reply that does not validate says ---


@BAD_REPLIES
async def test_the_error_names_places_and_types_but_not_the_reply(sm, reply):
    llm, _ = _llm(_reply(reply), sm)
    with pytest.raises(LLMError, match="did not match TurnDecision") as exc:
        await llm.parse(purpose=_purpose(), system="s", messages=[], schema=TurnDecision)
    assert "marzipan" not in str(exc.value)
    assert exc.value.__suppress_context__ and exc.value.__cause__ is None


async def test_the_error_says_where_and_what(sm):
    llm, _ = _llm(_reply(f'{{"role": 7, "words": "{SAID}"}}'), sm)
    with pytest.raises(LLMError) as exc:
        await llm.parse(purpose=_purpose(), system="s", messages=[], schema=DropRole)
    assert "role (string_type)" in str(exc.value) and "denies (missing)" in str(exc.value)


async def test_an_api_error_is_named_without_its_body(sm):
    import httpx2 as httpx

    body = {"type": "error", "error": {"type": "invalid_request_error", "message": SAID}}
    llm, _ = _llm(httpx.Response(400, json=body, headers={"request-id": "req_7"}), sm)
    with pytest.raises(LLMError) as exc:
        await llm.parse(purpose=_purpose(), system="s", messages=[], schema=DropRole)
    told = str(exc.value)
    assert "marzipan" not in told
    for part in ("BadRequestError", "400", "invalid_request_error", "req_7"):
        assert part in told


# --- every place that logs it ---


@BAD_REPLIES
async def test_a_turn_that_falls_back_does_not_log_the_reply(sm, logged, reply):
    llm, _ = _llm(_reply(reply), sm)
    eng, _ = make([], state=state_in("depth", 2), roles=views(2))
    eng._llm = llm
    await eng.respond("a full answer")
    assert "interview turn fell back" in logged.text and "marzipan" not in logged.text


@BAD_REPLIES
async def test_a_failed_scoring_call_does_not_log_the_reply(sm, session, logged, reply):
    made = await make_world(session)
    llm, _ = _llm(_reply(reply), _unlogged)  # the interview is not committed for other sessions
    with pytest.raises(ScoringFailedError):
        await score_interview(made.interview_id, llm, session)
    assert "scoring failed for role" in logged.text and "reading the answers" in logged.text
    assert "marzipan" not in logged.text


@BAD_REPLIES
async def test_a_failed_check_of_claims_does_not_log_the_reply(sm, logged, reply):
    llm, _ = _llm(_reply(reply), sm)
    with pytest.raises(LLMError):
        await read_words(llm, [("Pipelines: built them", SAID)])
    assert "second reading" in logged.text and "marzipan" not in logged.text


async def test_labels_the_model_made_up_are_not_logged(logged):
    """The labels are free text for the model, so it can put anything in them."""
    d = decision("Who used it?", must_haves_asked=[SAID, "M1"],
                 answered=[{"must_have": SAID, "has_done": True, "note": "x"}],
                 drop_roles=[DropRole(role="x", words="no", denies=SAID)])  # fmt: skip
    eng, _ = make([d], state=state_in("depth", 2), roles=views(2))
    await eng.respond("a full answer")
    assert "report: asks about" in logged.text and "M1" in logged.text
    assert "marzipan" not in logged.text


def _unlogged():
    raise RuntimeError("no usage log in this test")


# --- errors with a traceback ---


async def test_an_embedding_error_is_logged_without_its_text(logged):
    class Echo:
        async def embed(self, texts):
            raise ValueError(f"cannot embed {texts[0]!r}")

    eng, _ = make([decision()], embedder=Echo())
    await eng.respond(SAID)
    assert "could not embed" in logged.text and "ValueError" in logged.text
    assert "marzipan" not in logged.text


async def test_an_error_in_our_own_code_is_logged_without_its_text(logged, monkeypatch):
    eng, _ = make([decision()])
    monkeypatch.setattr(eng, "_short_note", lambda text, state: {}[text])  # a real KeyError
    await eng.respond(SAID)
    assert "KeyError" in logged.text and "_reply" in logged.text
    assert "marzipan" not in logged.text


def test_the_stand_in_keeps_types_chain_and_frames():
    try:
        try:
            raise KeyError(SAID)
        except KeyError as err:
            raise ValueError(SAID) from err
    except ValueError as err:
        safe = without_messages(err)
        assert safe.__traceback__ is err.__traceback__
    assert "ValueError" in str(safe) and "KeyError" in str(safe.__cause__)
    assert "marzipan" not in f"{safe!r}{safe.__cause__!r}"


class TakenMeanwhile(FakeLLM):
    """While the model works, something else stores a turn with the same number."""

    db = None

    async def parse(self, *, interview_id, **kw):
        self.db.add(TurnRow(interview_id=interview_id, n=2, speaker="candidate", text="x",
                            phase="opening", started_at=datetime.now(UTC)))  # fmt: skip
        await self.db.flush()
        return await super().parse(interview_id=interview_id, **kw)


class RowRefused(FakeLLM):
    """Postgres quotes the whole row when a check refuses it: "Failing row contains (...)"."""

    db = None

    async def parse(self, **kw):
        await self.db.execute(text("ALTER TABLE turns ADD CONSTRAINT only_one CHECK (n < 2)"))
        return await super().parse(**kw)


@pytest.mark.parametrize(
    ("model", "constraint"),
    [(TakenMeanwhile, "uq_turns_interview_id_n"), (RowRefused, "only_one")],
)
async def test_a_save_the_database_refuses_is_logged_without_the_answer(
    session, logged, model, constraint
):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    interview_id = interview.id
    llm = model([decision("Who?")])
    llm.db = session
    with pytest.raises(IntegrityError, match=constraint):
        await run_turn(interview_id, SAID, db=session, llm=llm, embedder=FakeEmbedder())
    (record,) = [r for r in logged.records if r.levelname == "ERROR"]
    assert str(interview_id) in record.getMessage() and record.exc_info
    assert "Traceback" in logged.text and "in _save" in logged.text
    assert "IntegrityError" in logged.text and constraint in logged.text
    assert "marzipan" not in logged.text


async def test_an_answer_the_driver_cannot_encode_is_not_logged(session, logged):
    """asyncpg quotes the value itself: "invalid input for query argument $5: '...'"."""
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    with pytest.raises(DBAPIError):
        await run_turn(interview.id, f"{SAID} \ud800", db=session,
                       llm=FakeLLM([decision("Who?")]), embedder=FakeEmbedder())  # fmt: skip
    assert "could not save the exchange" in logged.text and "marzipan" not in logged.text


def test_the_apps_engine_hides_parameters():
    from app.db.session import engine

    assert engine.sync_engine.hide_parameters
