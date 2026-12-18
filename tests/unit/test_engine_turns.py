"""The interview engine offline: work authorization, where and how they want to work, how long the
depth part lasts, and which roles stay in play."""

import pytest

from app.interview.state import OPENING_TOPICS, Line
from app.llm.client import LLMError
from tests.unit.interview_helpers import covers, decision, role_ids
from tests.unit.test_engine import AxisEmbedder, make, note, state_in, views

IDS = [str(i) for i in role_ids(6)]
LONG = "a full answer here"


def asked_about(text):
    """The lines of the note that name a must-have."""
    return [x for x in text.splitlines() if "Not asked about yet" in x]


# --- work authorization ---


@pytest.mark.parametrize(
    ("fact", "stored"),
    [("Canadian citizen, would need TN visa sponsorship", "needs sponsorship"),
     ("H-1B, needs a transfer", "needs sponsorship"),
     ("not authorized to work in the US today, would need sponsorship, probably a TN visa",
      "not authorized to work in the US, needs sponsorship"),
     ("US citizen", None)],
)  # fmt: skip
@pytest.mark.parametrize("claimed", [True, False])
async def test_an_answer_on_work_authorization_always_covers_it(fact, stored, claimed):
    """Also when the model sends the fact and forgets to list the topic."""
    d = decision(topics_covered=["work_authorization"] * claimed,
                 facts={"work_authorization": fact})  # fmt: skip
    eng, llm = make([d, decision()])
    await eng.respond("I'm a Canadian citizen, so I would need sponsorship, probably a TN visa")
    assert eng.state.covered_topics == ["work_authorization"]
    assert eng.state.facts.get("work_authorization") == stored
    await eng.respond(LONG)
    assert "work_authorization" not in next(
        x for x in note(llm).splitlines() if x.startswith("Topics left")
    )


ASKED = "Thanks. Are you authorized to work in the US, and would you need sponsorship?"


@pytest.mark.parametrize(
    ("answer", "stored"),
    [("I'm a Canadian citizen and I'm not authorized to work in the US today, so I would need "
      "sponsorship, probably a TN visa.", "not authorized to work in the US, needs sponsorship"),
     ("No, I'd need sponsorship, I'm on an H one B.", "needs sponsorship"),
     ("I'm a US citizen.", None)],
)  # fmt: skip
async def test_a_clear_answer_the_model_reports_nothing_about_is_covered(answer, stored):
    """Seen once in eight replays: the model avoided the citizenship by sending no fact at all, so
    the topic stayed open and was asked again."""
    eng, llm = make([decision(), decision()], history=[Line(speaker="interviewer", text=ASKED)])
    await eng.respond(answer)
    left = next(x for x in note(llm).splitlines() if x.startswith("Topics left"))
    assert "work_authorization" not in left  # the model is not told to ask for it again
    assert eng.state.covered_topics == ["work_authorization"]
    assert eng.state.facts.get("work_authorization") == stored


async def test_a_question_back_or_another_subject_is_no_answer_on_authorization():
    for last, said in ((ASKED, "What do you mean by sponsorship?"),
                       ("What did you build?", "A visa application tracker for a law firm."),
                       (ASKED, "I'd rather talk about the job first.")):  # fmt: skip
        eng, _ = make([decision()], history=[Line(speaker="interviewer", text=last)])
        await eng.respond(said)
        assert eng.state.covered_topics == [], said


async def test_an_answer_on_authorization_survives_a_failed_call():
    eng, _ = make([LLMError("x")], history=[Line(speaker="interviewer", text=ASKED)])
    await eng.respond("No, I would need sponsorship.")
    assert eng.state.covered_topics == ["work_authorization"]
    assert eng.state.facts == {"work_authorization": "needs sponsorship"}


# --- where they are and the setup they want ---


async def test_location_needs_the_place_and_the_setup():
    one = decision(topics_covered=["location_work_model"], facts={"location_work_model": "Denver"})
    two = decision(topics_covered=["location_work_model"],
                   facts={"location_work_model": "remote is best"})  # fmt: skip
    eng, llm = make([one, two, decision()])
    await eng.respond("I live in Denver")
    assert eng.state.covered_topics == []
    await eng.respond("Remote is best for me")
    assert "location_work_model (still missing: the setup they want" in note(llm)
    assert eng.state.facts["location_work_model"] == "Denver; remote is best"  # nothing is lost
    assert eng.state.covered_topics == ["location_work_model"]


async def test_the_setup_alone_still_lacks_the_place():
    eng, llm = make([decision(**covers("availability") | dict(
        topics_covered=["location_work_model"], facts={"location_work_model": "Fully remote"})),
        decision()])  # fmt: skip
    await eng.respond("I'd need it to be fully remote")
    assert eng.state.covered_topics == []
    await eng.respond(LONG)
    assert "location_work_model (still missing: where they are based)" in note(llm)


async def test_half_a_location_can_be_declined():
    eng, _ = make([decision(facts={"location_work_model": "remote"}),
                   decision(topics_declined=["location_work_model"])])  # fmt: skip
    await eng.respond("Remote, please")
    await eng.respond("I'd rather not say where I live")
    assert eng.state.covered_topics == ["location_work_model"]
    assert eng.state.declined_topics == ["location_work_model"]
    assert eng.state.facts["location_work_model"] == "remote"


# --- how long depth lasts ---


async def test_the_models_word_alone_does_not_close_before_four_depth_answers():
    eng, _ = make([decision(ready_to_close=True)] * 4, state=state_in("depth", 2), roles=views(2))
    for _ in range(3):
        assert (await eng.respond(LONG)).phase == "depth"
    assert (await eng.respond(LONG)).phase == "close"


async def test_depth_ends_after_ten_answers():
    eng, _ = make([decision()] * 10, state=state_in("depth", 2), roles=views(2))
    for _ in range(9):
        assert (await eng.respond(LONG)).phase == "depth"
    assert (await eng.respond(LONG)).phase == "close"
    assert eng.state.depth_answers == 10


async def test_only_answers_to_depth_questions_count():
    eng, _ = make([decision()] * 2, state=state_in("narrowing", 3), roles=views(3))
    assert (await eng.respond(LONG)).phase == "depth"
    assert eng.state.depth_answers == 0
    await eng.respond(LONG)
    assert eng.state.depth_answers == 1


# --- the candidate cannot say more ---


@pytest.mark.parametrize(
    "answer",
    ["I don't remember the details of that one, sorry.", "I'd rather not guess at that.",
     "Honestly, I can't recall which tool ran those jobs.", "I do not recall the numbers.",
     "I\u2019d rather not go into that.", "I'm not able to speak to the integrations.",
     "I can't speak to that in much detail.", "I dont know how that part worked.",
     "That's all I can say about it, really.", "I don't have a specific example for you."],
)  # fmt: skip
async def test_cannot_say_more_moves_on_to_another_must_have(answer):
    eng, llm = make([decision()], state=state_in("depth", 2), roles=views(2))
    await eng.respond(answer)
    assert "cannot say more" in note(llm) and "different must-have" in note(llm)


@pytest.mark.parametrize(
    "answer",
    ["I wrote the checks myself and they page me when a load is late.",
     "We remember every run in a log table.", "I know the tool well, it is Airflow.",
     "People said they can't do without the report now."],
)  # fmt: skip
async def test_a_real_answer_is_not_taken_for_cannot_say(answer):
    eng, llm = make([decision()], state=state_in("depth", 2), roles=views(2))
    await eng.respond(answer)
    assert "cannot say more" not in note(llm)


async def test_a_must_have_they_cannot_say_more_about_counts_as_asked():
    d = decision(nothing_more_on=["M2", "M99"])
    eng, llm = make([d, decision()], state=state_in("depth", 2), roles=views(2))
    await eng.respond("I'd rather not guess")
    assert eng.state.must_haves_asked == [f"{IDS[0]}:1"]
    await eng.respond(LONG)
    assert not any("M2 " in x for x in asked_about(note(llm)))


# --- roles in play ---


async def test_opening_drops_leave_three_roles():
    eng, _ = make([decision(drop_roles=IDS[:4])], roles=views(5), embedder=AxisEmbedder(2))
    await eng.respond("I'd need it to be fully remote")
    # The one not ruled out, and the closest of the others.
    kept = {str(r) for r in eng.state.roles_in_play}
    assert len(kept) == 3 and {IDS[4], IDS[2]} <= kept


async def test_opening_with_few_roles_drops_none():
    eng, _ = make([decision(drop_roles=IDS[:2])], roles=views(2))
    await eng.respond(LONG)
    assert len(eng.state.roles_in_play) == 2


@pytest.mark.parametrize("phase", ["close", "depth"])
async def test_drops_on_the_last_turns_are_ignored(phase):
    """Reply phases done and close: nothing is asked about a role any more."""
    eng, _ = make([decision("Thanks for that.", drop_roles=IDS[:2])], roles=views(3),
                  state=state_in(phase, 3, depth_answers=9))  # fmt: skip
    assert (await eng.respond(LONG)).phase in ("close", "done")
    assert len(eng.state.roles_in_play) == 3


@pytest.mark.parametrize("phase", ["narrowing", "depth"])
async def test_when_no_role_is_left_three_general_questions_then_the_close(phase):
    eng, llm = make([decision(drop_roles=IDS[:5])] + [decision()] * 4, state=state_in(phase),
                    chunk_vecs=[[0.0] * 1024])  # fmt: skip
    assert (await eng.respond("I'm a nurse, I have never done any of that")).phase == phase
    assert eng.state.roles_in_play == []
    for _ in range(2):
        assert (await eng.respond(LONG)).phase == "depth"
        told = note(llm)
        assert "what they do and what they want next" in told
        assert "skill" not in told and not any(i in told for i in IDS)  # no role, no must-have
    assert (await eng.respond(LONG)).phase == "close"


async def test_old_saved_state_still_loads_without_the_new_counts():
    old = state_in("depth", 2).model_dump(mode="json")
    for key in ("depth_answers", "general_answers", "held_roles"):
        del old[key]
    eng, _ = make([decision()], state=type(state_in("depth")).model_validate(old), roles=views(2))
    assert (await eng.respond(LONG)).phase == "depth"


async def test_roles_the_opening_kept_back_are_named_once_the_work_is_the_subject():
    eng, llm = make([decision(drop_roles=IDS[:3], **covers(*OPENING_TOPICS)), decision(),
                     decision()], roles=views(3))  # fmt: skip
    await eng.respond("I'm a nurse")
    assert len(eng.state.roles_in_play) == 3
    assert "Seemed to be ruled out" not in note(llm)
    await eng.respond(LONG)
    assert eng.state.phase == "depth"
    assert "Seemed to be ruled out earlier: Role0, Role1, Role2" in note(llm)
    await eng.respond(LONG)  # decided once: not repeated
    assert "Seemed to be ruled out" not in note(llm)


# --- how a reply begins ---


@pytest.mark.parametrize(
    ("last", "told"),
    [("Thanks. What did you build?", True), ("Okay, what did you build?", True),
     ("Got it. What next?", True), ("What did you build there?", False),
     ("Let's turn to the data side. What did you build?", False)],
)  # fmt: skip
async def test_two_replies_in_a_row_do_not_open_with_a_filler(last, told):
    eng, llm = make([decision()], state=state_in("depth", 2), roles=views(2),
                    history=[Line(speaker="interviewer", text=last)])  # fmt: skip
    await eng.respond(LONG)
    assert ("Begin this one with the question" in note(llm)) is told


@pytest.mark.parametrize("phase", ["opening", "narrowing", "depth"])
async def test_only_the_close_sums_up(phase):
    eng, llm = make([decision()], state=state_in(phase, 4), roles=views(4))
    await eng.respond(LONG)
    assert "The call goes on after this" in note(llm)


# --- a close that comes early ---

CLOSING = "So you build pipelines. A recruiter follows up. Did I get anything wrong or leave out?"


@pytest.mark.parametrize(("answers", "phase"), [(3, "close"), (1, "depth")])
async def test_a_closing_reply_in_depth_is_the_close(answers, phase):
    """Otherwise the next reply would close a second time. Not before four depth answers."""
    eng, _ = make([decision(CLOSING), decision("Thank you. Goodbye.")],
                  state=state_in("depth", 2, depth_answers=answers), roles=views(2))  # fmt: skip
    turn = await eng.respond(LONG)
    assert (turn.phase, eng.state.phase, turn.done) == (phase, phase, False)
    if phase == "close":
        assert (await eng.respond("No, that's right")).done


async def test_a_closing_reply_counts_when_every_must_have_was_asked():
    eng, _ = make([decision(CLOSING, drop_roles=IDS[:1], must_haves_asked=["M4", "M5", "M6"])],
                  state=state_in("depth", 2), roles=views(2))  # fmt: skip
    assert (await eng.respond(LONG)).phase == "close"


async def test_a_closing_reply_in_the_opening_changes_nothing():
    eng, _ = make([decision(CLOSING)])
    assert (await eng.respond(LONG)).phase == "opening"


# --- a second try when the reply breaks a rule of the conversation ---

START = "When could you realistically start in a new role?"


@pytest.mark.parametrize(
    ("bad", "told"),
    [(f"Thanks. {START}", "already asked"),
     ("When could you realistically start a new role?", "already asked"),
     ("What did you build? Tell me about one part.", "asks for 2 things"),
     ("What did you build? Who used it?", "asks for 2 things")],
)  # fmt: skip
async def test_a_repeated_or_double_question_is_written_again(bad, told):
    eng, llm = make([decision(bad), decision("Where are you based?")],
                    history=[Line(speaker="interviewer", text=f"Okay. {START}"),
                             Line(speaker="candidate", text="In three weeks."),
                             Line(speaker="interviewer", text="What do you do?")])  # fmt: skip
    assert (await eng.respond("I build data pipelines")).text == "Where are you based?"
    assert len(llm.calls) == 2
    assert told in note(llm) and bad in note(llm)
    assert note(llm).startswith(note(llm, 0))  # the same instructions, plus the correction


async def test_there_is_only_one_second_try_and_it_may_fail():
    twice = "What did you build? Who used it?"
    eng, llm = make([decision(twice), decision(twice)])
    assert (await eng.respond(LONG)).text == twice
    assert len(llm.calls) == 2
    eng, _ = make([decision(twice), LLMError("x")])
    assert (await eng.respond(LONG)).text == twice  # better than a neutral line
    assert eng.state.failures == 0


@pytest.mark.parametrize(
    "fine",
    ["Tell me about the job you run at night.", "When did the job first run in production?"],
)
async def test_an_ordinary_question_needs_no_second_try(fine):
    eng, llm = make([decision(fine)], history=[Line(speaker="interviewer", text=START)])
    assert (await eng.respond(LONG)).text == fine
    assert len(llm.calls) == 1


async def test_a_question_in_the_goodbye_is_written_again():
    eng, llm = make([decision("Thanks. Anything else?"), decision("Thanks. Goodbye.")],
                    state=state_in("close"))  # fmt: skip
    turn = await eng.respond("All good")
    assert (turn.text, turn.done) == ("Thanks. Goodbye.", True)


async def test_the_place_is_asked_for_on_its_own():
    eng, llm = make([decision()])
    await eng.respond(LONG)
    assert "location_work_model (first only where they are based)" in note(llm)


async def test_digging_into_what_they_cannot_say_is_written_again():
    """Seen in a run: two more questions about one retraining after "I don't have the details"."""
    eng, llm = make([decision(must_haves_asked=["M2"]),
                     decision("Which one changed most?", must_haves_asked=["M2"]),
                     decision("Who read the reports?", must_haves_asked=["M3"])],
                    state=state_in("depth", 2), roles=views(2))  # fmt: skip
    await eng.respond(LONG)
    turn = await eng.respond("I don't have the details of one in front of me.")
    assert turn.text == "Who read the reports?"
    assert "cannot say more about M2" in note(llm)


async def test_a_follow_up_on_a_real_answer_stays():
    eng, llm = make([decision(must_haves_asked=["M2"]),
                     decision("Which one changed most?", must_haves_asked=["M2"])],
                    state=state_in("depth", 2), roles=views(2))  # fmt: skip
    await eng.respond(LONG)
    assert (await eng.respond(LONG)).text == "Which one changed most?"
