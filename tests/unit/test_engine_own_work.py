"""Which work a question may be about: no runs of "have you ever" for other roles, and nothing more
about tools once someone says that they are from another field."""

import pytest

from tests.unit.interview_helpers import asked_all, covers, decision, role_ids
from tests.unit.test_engine import make, note, state_in, views
from tests.unit.test_engine_guards import IDS, LONG, drop, far, open_line, told

NO = "No, I have not done that kind of thing."
PHASES = pytest.mark.parametrize("phase", ["narrowing", "depth"])


def last(llm):
    return note(llm).splitlines()[-1]


def shown(*keys, has_done=True):
    return {k: {"note": "ran it", "has_done": has_done} for k in keys}


# --- the turn after a question for another role is about their own work ---


@PHASES
async def test_after_a_question_for_another_role_the_next_is_about_their_own_work(phase):
    """Round 7, forward_deployed 16 to 24: five plain "no" in a row."""
    start = state_in(phase, 4, last_asked=[f"{IDS[1]}:1"], must_haves_asked=[f"{IDS[1]}:1"],
                     answered=shown(f"{IDS[0]}:0", f"{IDS[1]}:0"))  # fmt: skip
    eng, llm = make([decision("What did that tool replace?"),
                     decision("Who led it?", must_haves_asked=["M6"]), decision()],
                    state=start, roles=views(4), **far())  # fmt: skip
    assert (await eng.respond(NO)).text == "What did that tool replace?"
    assert len(llm.calls) == 1  # no must-have is needed for that question
    told_ = note(llm)
    assert "their own work" in told_ and "ask one thing about it" in told_
    assert "Open must-haves" not in told_ and "Not asked about yet" not in told_
    assert "direction fits" not in told_ and "Take one must-have" not in told_
    assert "another role needs" not in told_ and "Ask about its must-haves" not in told_
    assert "Your last question was about M5" in told_  # so that the answer is still reported
    await eng.respond(LONG)  # and then other roles again
    assert "Open must-haves" in note(llm) and "their own work" not in note(llm)
    await eng.respond(NO)
    assert "their own work" in note(llm)


async def test_no_two_questions_in_a_row_are_for_other_roles():
    ask = [decision(f"What about {x}?", must_haves_asked=[x]) for x in ("M4", "M7", "M10", "M13")]
    own = [decision(f"How did {x} go?") for x in ("one", "two", "three", "four")]
    script = [d for pair in zip(ask, own, strict=True) for d in pair]
    eng, llm = make(script, state=state_in("narrowing"), **far())
    labels = []
    for _ in range(6):
        await eng.respond(LONG)
        labels.append(bool(eng.state.last_asked))
    assert labels == [True, False] * 3 and len(llm.calls) == 6


async def test_after_a_question_that_stays_without_a_must_have_the_next_is_their_own_work():
    """Trial of round 8, injector 21 to 30: nobody can tell whose role such a question is for."""
    eng, llm = make([decision("Have you run events?")] * 2 + [
                        decision("How was that?"),
                        decision("Who ran it?", must_haves_asked=["M1"])],
                    state=state_in("narrowing"), need_labels=True, **far())  # fmt: skip
    await eng.respond(LONG)
    assert len(llm.calls) == 2  # it was asked for the label once, then let through
    await eng.respond(NO)
    assert "their own work" in note(llm) and "another piece of work" not in note(llm)
    await eng.respond(LONG)
    assert "Open must-haves" in note(llm)


async def test_a_question_on_the_closest_role_does_not_start_an_own_work_turn():
    for asked in ([f"{IDS[0]}:1"], [f"{IDS[0]}:1", f"{IDS[1]}:1"], []):
        eng, llm = make([decision()], state=state_in("narrowing", 4, last_asked=asked),
                        roles=views(4), **far())  # fmt: skip
        await eng.respond(LONG)
        assert "Open must-haves" in note(llm)


async def test_a_label_of_another_role_is_a_fault_on_an_own_work_turn():
    start = state_in("narrowing", 4, last_asked=[f"{IDS[1]}:0"], closed=[f"{IDS[0]}:1"],
                     answered=shown(f"{IDS[0]}:1"), must_haves_asked=[f"{IDS[0]}:1"])  # fmt: skip
    eng, llm = make([decision("Have you run clusters?", must_haves_asked=["M7"]),
                     decision("How big was it?", must_haves_asked=["M2"])],
                    state=start, roles=views(4), **far())  # fmt: skip
    # What they have told already is just what is wanted here: "already told" stays out of it.
    assert (await eng.respond(NO)).text == "How big was it?"
    assert len(llm.calls) == 2
    assert "already told you about" in last(llm) and "M8" not in last(llm)


async def test_two_own_work_turns_in_a_row_are_about_different_work():
    """Trial of round 8, staff_engineer 35 and 37: one evaluation set, down to a single question."""
    start = state_in("depth", 1, must_haves_asked=asked_all(0), last_asked=[f"{IDS[0]}:2"])
    eng, llm = make([decision(), decision()], state=start, roles=views(1))
    await eng.respond(LONG)
    assert "another piece of work" not in note(llm)
    await eng.respond(LONG)
    assert "another piece of work" in note(llm)


async def test_a_bare_no_is_not_followed_up_on_an_own_work_turn():
    start = state_in("narrowing", 4, last_asked=[f"{IDS[1]}:0"], open_question=True)
    eng, llm = make([decision(), decision()], state=start, roles=views(4), **far())
    await eng.respond("No.")
    assert "Follow up once on the same subject" not in note(llm)
    start = state_in("narrowing", 4, last_asked=[f"{IDS[1]}:0"])
    eng, llm = make([decision()], state=start, roles=views(4), **far())
    await eng.respond("I can't speak to that.")
    assert "ask about a different must-have" not in note(llm)
    assert "nothing_more_on" in note(llm)


async def test_the_opening_keeps_to_its_topics():
    eng, llm = make([decision()], state=state_in("opening", 4, last_asked=[f"{IDS[1]}:0"]),
                    roles=views(4), **far())  # fmt: skip
    await eng.respond(NO)
    assert "Topics left" in note(llm) and "their own work" not in note(llm)


@PHASES
async def test_a_question_about_work_names_its_must_have_on_other_turns(phase):
    eng, llm = make([decision("How was that?"), decision("How was this?")],
                    state=state_in(phase, 4, answered=shown(f"{IDS[0]}:0")), roles=views(4),
                    need_labels=True, **far())  # fmt: skip
    assert (await eng.respond(LONG)).text == "How was this?"  # a fault once, then it is said
    assert len(llm.calls) == 2
    assert "must_haves_asked" in last(llm) and "M2 " in last(llm)


async def test_no_label_is_needed_when_nothing_is_open():
    start = state_in("depth", 1, depth_answers=1, must_haves_asked=asked_all(0))
    eng, llm = make([decision("How was that?")], state=start, roles=views(1), need_labels=True)
    await eng.respond(LONG)
    assert len(llm.calls) == 1 and "their own work" in note(llm)


# --- which roles depth asks about ---


async def test_depth_asks_about_another_role_only_if_something_of_it_was_shown():
    start = state_in("depth", 3, answered=shown(f"{IDS[0]}:0", f"{IDS[0]}:1", f"{IDS[1]}:2"))
    eng, llm = make([decision("How?", must_haves_asked=["M7"]),
                     decision("Who?", must_haves_asked=["M4"])],
                    state=start, roles=views(3), **far())  # fmt: skip
    assert (await eng.respond(LONG)).text == "Who?"
    line = open_line(llm)
    assert [f"M{n} " in line for n in range(1, 10)] == [False] * 2 + [True] * 3 + [False] * 4
    assert len(eng.state.roles_in_play) == 3  # it stays in play: the rest is for the recruiter


async def test_narrowing_still_asks_about_roles_of_which_nothing_was_shown():
    eng, llm = make([decision()], state=state_in("narrowing", 4), roles=views(4), **far())
    await eng.respond(LONG)
    assert "M10 " in open_line(llm)


async def test_the_closest_role_is_done_with_when_its_main_work_is_denied_and_nothing_shown():
    """Round 7, off_profile 23 to 27: three more questions on design documents and back ends."""
    denied = shown(f"{IDS[0]}:0", has_done=False)
    start = state_in("depth", 3, answered=denied, must_haves_asked=[f"{IDS[0]}:0"])
    eng, llm = make([decision("How do you teach?")], state=start, roles=views(3), **far())
    await eng.respond(LONG)
    assert "their own work" in note(llm) and "Open must-haves" not in note(llm)
    one = denied | shown(f"{IDS[0]}:1")
    start = state_in("depth", 3, answered=one, must_haves_asked=[f"{IDS[0]}:0"])
    eng, llm = make([decision()], state=start, roles=views(3), **far())
    await eng.respond(LONG)
    assert "M3 " in open_line(llm)


@pytest.mark.parametrize(
    ("answers", "asked", "ready", "phase"),
    [(3, 3, True, "close"), (2, 3, True, "depth"), (3, 2, True, "depth"), (3, 3, False, "depth")],
)
async def test_depth_also_ends_when_the_model_is_ready(answers, asked, ready, phase):
    """Four answers with this one, the closest role asked about in full, another still open."""
    known = shown(f"{IDS[0]}:0", f"{IDS[0]}:1", f"{IDS[1]}:0")
    start = state_in("depth", 2, depth_answers=answers, ready_to_close=ready, answered=known,
                     must_haves_asked=asked_all(0, asked))  # fmt: skip
    eng, _ = make([decision()], state=start, roles=views(2), **far())
    assert (await eng.respond(LONG)).phase == phase


async def test_a_closest_role_that_is_done_with_does_not_hold_up_the_close():
    start = state_in("depth", 2, depth_answers=3, must_haves_asked=[f"{IDS[0]}:0"],
                     answered=shown(f"{IDS[0]}:0", has_done=False))  # fmt: skip
    eng, _ = make([decision()], state=start, roles=views(2), **far())
    assert (await eng.respond(LONG)).phase == "close"


# --- someone from another field ---

FIELD = [
    ("No, I haven't, not at all. I've never programmed or worked on any software or models, "
     "outside of the record system.", "I've never programmed or worked on any software or models"),
    ("Honestly, I've never worked in tech at all.", "I've never worked in tech at all"),
    ("I know nothing about computers.", "I know nothing about computers"),
]


@PHASES
@pytest.mark.parametrize(("answer", "words"), FIELD)
async def test_no_tech_work_at_all_drops_every_role(phase, answer, words):
    d = decision("What do you enjoy?", drop_roles=[drop(i, words, "field") for i in IDS[:5]])
    eng, llm = make([d, decision(), decision(), decision()], state=state_in(phase), **far())
    await eng.respond(answer)
    assert eng.state.roles_in_play == []
    phases = [(await eng.respond(LONG)).phase for _ in range(3)]
    assert phases == ["depth", "depth", "close"]
    assert "None of the roles is left" in note(llm, 1)


async def test_no_tech_work_in_the_opening_still_leaves_the_topics_to_ask():
    answer, words = FIELD[1]
    every = [drop(i, words, "field") for i in IDS[:5]]
    first = decision(drop_roles=every, **covers("current_role"))
    eng, llm = make([first, *[decision()] * 5])
    await eng.respond(answer)
    assert eng.state.roles_in_play == []
    for _ in range(4):
        assert (await eng.respond(LONG)).phase == "opening"
    assert "Topics left" in note(llm) and "Open must-haves" not in note(llm)
    assert eng.state.general_answers == 0


@pytest.mark.parametrize(
    ("answer", "words", "answered"),
    [("I've never worked in tech at all.", "never worked in software", []),  # not their words
     ("I love my work at the hospital.", "I love my work at the hospital", []),
     ("I've never worked in tech at all.", "never worked in tech at all", told("M2")),
     ("No.", "No", []),
     # A wish, not a word on what they have done (seen in a trial run).
     ("I'm a nurse. I want to get away from shift work.", "get away from shift work", [])],
)  # fmt: skip
async def test_another_field_needs_a_real_denial_and_nothing_shown(answer, words, answered):
    d = decision(answered=answered, drop_roles=[drop(i, words, "field") for i in IDS[:3]])
    eng, _ = make([d], state=state_in("depth", 3), roles=views(3), **far())
    await eng.respond(answer)
    assert len(eng.state.roles_in_play) == 3


async def test_the_note_names_the_value_for_another_field():
    eng, llm = make([decision()], state=state_in("narrowing"), **far())
    await eng.respond(LONG)
    assert '"field"' in note(llm) and '"field"' in llm.calls[0]["system"]


async def test_a_correction_brings_back_a_role_dropped_for_the_field():
    words = "I've never worked in tech at all"
    back = [{"role": IDS[1], "words": "I did write software"}]
    eng, _ = make([decision(drop_roles=[drop(i, words, "field") for i in IDS[:3]]),
                   decision(restore_roles=back)], state=state_in("depth", 3), roles=views(3),
                  **far())  # fmt: skip
    await eng.respond(words)
    await eng.respond("Well, I did write software once.")
    assert eng.state.roles_in_play == [role_ids(2)[1]]
