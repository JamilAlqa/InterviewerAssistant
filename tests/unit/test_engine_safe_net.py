"""Errors in our own code around a turn: logged, answered with a neutral line, never a dead end."""

import logging

import pytest

from app.interview import engine as engine_module
from app.interview.engine import FALLBACK_CLOSE, FALLBACK_GOODBYE, FALLBACKS, InterviewEngine
from app.interview.state import InterviewFinishedError
from app.llm.client import FakeScriptError, LLMError
from tests.unit.interview_helpers import decision, role_ids
from tests.unit.test_engine import make, state_in, views
from tests.unit.test_engine_guards import IDS, LONG, far


def once(monkeypatch, owner, name):
    """Make a function fail on its first call only."""
    real, calls = getattr(owner, name), []

    def broken(*a, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("by_id")
        return real(*a, **kw)

    monkeypatch.setattr(owner, name, broken)


@pytest.mark.parametrize(
    ("owner", "name", "calls"),
    [(InterviewEngine, "_apply", 2), (engine_module, "render_messages", 1),
     (InterviewEngine, "_next_phase", 1), (InterviewEngine, "_faults", 2)],
)  # fmt: skip
async def test_an_error_in_our_code_is_a_neutral_line_and_the_next_turn_works(
    monkeypatch, caplog, owner, name, calls
):
    once(monkeypatch, owner, name)
    eng, llm = make([decision("Who used it?", must_haves_asked=["M1"])] * 2,
                    state=state_in("depth", 2), roles=views(2), **far())  # fmt: skip
    with caplog.at_level(logging.ERROR, logger="app.interview.engine"):
        turn = await eng.respond(LONG)
    assert (turn.text, turn.phase) == (FALLBACKS[0], "depth")
    assert eng.state.failures == 1 and eng.state.must_haves_asked == []
    assert [x.text for x in eng.history][-2:] == [LONG, turn.text]
    (record,) = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert record.exc_info and LONG not in record.getMessage()
    assert (await eng.respond(LONG)).text == "Who used it?"
    assert len(llm.calls) == calls and eng.state.failures == 0


@pytest.mark.parametrize("name", ["_apply", "_next_phase", "_spoken"])
async def test_a_permanent_error_ends_politely(monkeypatch, name):
    def broken(*a, **kw):
        raise ValueError("every time")

    monkeypatch.setattr(InterviewEngine, name, broken)
    eng, _ = make([decision()] * 5, state=state_in("depth", 2), roles=views(2))
    turns = [await eng.respond(LONG) for _ in range(4)]
    assert [t.phase for t in turns] == ["depth", "depth", "close", "done"]
    assert turns[2].text == FALLBACK_CLOSE and turns[3].text == FALLBACK_GOODBYE
    assert turns[3].done and len(eng.history) == 8
    with pytest.raises(InterviewFinishedError):
        await eng.respond(LONG)


async def test_model_errors_and_our_errors_count_together(monkeypatch):
    once(monkeypatch, InterviewEngine, "_apply")
    eng, _ = make([decision(), LLMError("x"), LLMError("x")], state=state_in("depth", 2),
                  roles=views(2))  # fmt: skip
    assert [(await eng.respond(LONG)).phase for _ in range(3)] == ["depth", "depth", "close"]


async def test_a_wrong_test_script_is_not_hidden():
    eng, _ = make([])
    with pytest.raises(FakeScriptError):
        await eng.respond(LONG)


async def test_roles_without_a_row_are_removed_on_load():
    gone = role_ids(5)[4]
    start = state_in("depth", 5, held_roles=[gone], restored_roles=[gone],
                     last_asked=[f"{gone}:0"], must_haves_asked=[f"{gone}:0", f"{IDS[0]}:1"],
                     closed=[f"{gone}:0"],
                     answered={f"{gone}:1": {"note": "", "has_done": True}})  # fmt: skip
    eng, _ = make([decision()], state=start, roles=views(2))
    s = eng.state
    assert s.roles_in_play == s.role_ids == role_ids(2)
    assert not (s.held_roles or s.restored_roles or s.last_asked or s.closed or s.answered)
    assert s.must_haves_asked == [f"{IDS[0]}:1"]
    assert (await eng.respond(LONG)).phase == "depth"


async def test_no_role_left_ends_politely():
    eng, llm = make([decision()])
    eng = InterviewEngine(llm, eng._embedder, [], eng._profile, state_in("narrowing", 2))
    first, second = await eng.respond(LONG), await eng.respond(LONG)
    assert (first.text, first.phase) == (FALLBACK_CLOSE, "close")
    assert (second.text, second.done) == (FALLBACK_GOODBYE, True)
    assert llm.calls == []


def test_a_new_interview_still_needs_a_role():
    eng, llm = make([])
    with pytest.raises(ValueError, match="at least one role"):
        InterviewEngine(llm, eng._embedder, [], eng._profile)
