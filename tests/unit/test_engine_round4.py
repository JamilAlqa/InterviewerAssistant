"""Fix round 4: the own-work question, two things joined on it, how answers to it count, an email
that arrives as a fact, and a close that comes too early in the opening and in narrowing."""

from pathlib import Path

import pytest

from app.interview import messages
from app.interview.faults import find_faults
from app.interview.state import OPENING_TOPICS
from app.llm.client import LLMError
from tests.unit.interview_helpers import asked_all, decision, profile
from tests.unit.test_engine import AxisEmbedder, make, note, state_in, views
from tests.unit.test_engine_guards import IDS, LONG, far

CLOSING = "So you build pipelines. A recruiter follows up. Did I get anything wrong or leave out?"
NO = "No, I have not done that kind of thing."
ELSEWHERE = [f"{IDS[1]}:1"]  # the last question was for a role other than the closest

OWN_WORK = (
    "This question is about their own work, not about what a role needs. Pick one piece of work "
    "they have told you about, or a job in their resume, and ask one thing about it that anyone "
    "who did that work can answer from memory, such as what they did in it themselves, how it "
    "works, who it is for, how they notice that something is wrong, or what changed once it was "
    "in use. Choose one of these, a different kind than last time, and leave the others out: the "
    'question has one question word and no second half after "and". Do not ask for the hardest, '
    "first, last or most frequent case, or what they made from scratch: people cannot call those "
    "up on a phone call. Never ask whether they have done something else, and leave the other "
    "must-haves for later, whatever the instructions say about this part of the call. "
    "must_haves_asked stays empty, unless the detail shows a must-have of the role that is "
    "closest."
)


# --- 1. the text of the own-work question ---


def test_the_own_work_text_is_exactly_what_was_asked_for():
    assert messages.OWN_WORK == OWN_WORK


# --- 2. two things joined on an own-work turn ---

JOINED = [
    "Who used it, and what changed?",
    "What did you do in that project, and how did it work?",
    "How did it work, and why was it done that way?",
    "What did you do there, and who was it for?",
    "What did you own, and which part was yours?",
    "How do you notice a problem, and when does it page you?",
    "What did you do, and where did it run?",
]


@pytest.mark.parametrize("reply", JOINED)
async def test_a_second_half_after_and_is_two_things_joined_on_an_own_work_turn(reply):
    start = state_in("narrowing", 4, last_asked=ELSEWHERE)
    eng, llm = make([decision(reply), decision("Who used it?")], state=start, roles=views(4),
                    **far())  # fmt: skip
    assert (await eng.respond(NO)).text == "Who used it?"
    assert len(llm.calls) == 2 and "their own work" in note(llm, 0)
    assert "joins two" in note(llm)


@pytest.mark.parametrize("reply", ["Who used it, and what changed?", JOINED[3]])
async def test_other_turns_keep_the_old_rule(reply):
    """"and what changed" is short, and "and who was it for" points back: both pass elsewhere."""
    start = state_in("narrowing", 4)
    eng, llm = make([decision(reply, must_haves_asked=["M1"])], state=start, roles=views(4),
                    **far())  # fmt: skip
    assert (await eng.respond(LONG)).text == reply
    assert len(llm.calls) == 1


@pytest.mark.parametrize(
    "reply",
    ["What did you do in it yourself?", "Who is it for, the sales team?",
     "What changed once it was in use, for you and the team?", "Tell me how it works."],
)
async def test_one_question_is_fine_on_an_own_work_turn(reply):
    start = state_in("narrowing", 4, last_asked=ELSEWHERE)
    eng, llm = make([decision(reply)], state=start, roles=views(4), **far())
    assert (await eng.respond(NO)).text == reply
    assert len(llm.calls) == 1


def test_the_fault_is_the_one_for_two_things_joined():
    s = state_in("narrowing", 4)
    kw = dict(keys={}, cannot_say=False, explain_roles=False, may_close=False, auth_settled=False,
              askable=set(), open_must_haves="", closest=set())  # fmt: skip
    d = decision("Who used it, and what changed?")
    assert [f.kind for f in find_faults(d, s, [], own_work=True, **kw)] == ["two things joined"]
    assert find_faults(d, s, [], own_work=False, **kw) == []


# --- 3. answers to own-work questions in narrowing count toward the four ---


async def test_an_own_work_answer_in_narrowing_counts_once_and_others_do_not():
    start = state_in("narrowing", 4, last_asked=ELSEWHERE)
    eng, _ = make([decision(), decision(), decision()], state=start, roles=views(4), **far())
    await eng.respond(NO)  # answers a question for another role: the next one is own work
    assert (eng.state.own_work_answers, eng.state.last_own_work) == (0, True)
    await eng.respond(LONG)  # answers the own-work question
    assert (eng.state.own_work_answers, eng.state.last_own_work) == (1, False)
    await eng.respond(LONG)  # answers an ordinary question
    assert (eng.state.own_work_answers, eng.state.depth_answers) == (1, 0)


@pytest.mark.parametrize(("own", "phase"), [(0, "depth"), (1, "depth"), (2, "close")])
async def test_own_work_answers_count_toward_the_minimum_of_four(own, phase):
    start = state_in("depth", 2, depth_answers=1, own_work_answers=own, ready_to_close=True,
                     must_haves_asked=asked_all(0))  # fmt: skip
    eng, _ = make([decision(ready_to_close=True)], state=start, roles=views(2),
                  embedder=AxisEmbedder(0))  # fmt: skip
    assert (await eng.respond(LONG)).phase == phase


async def test_the_minimum_counts_them_but_the_maximum_of_ten_does_not():
    start = state_in("depth", 2, depth_answers=8, own_work_answers=5)
    eng, _ = make([decision()] * 2, state=start, roles=views(2), embedder=AxisEmbedder(0))
    assert (await eng.respond(LONG)).phase == "depth"  # nine of depth; the rest does not count
    assert (await eng.respond(LONG)).phase == "close"
    assert eng.state.depth_answers == 10


async def test_a_closest_role_that_is_told_in_full_closes_without_filler():
    """Two own-work answers in narrowing plus two in depth are the four."""
    start = state_in("depth", 2, depth_answers=0, own_work_answers=2,
                     must_haves_asked=asked_all(0) + asked_all(1))  # fmt: skip
    eng, _ = make([decision()] * 2, state=start, roles=views(2), embedder=AxisEmbedder(0))
    assert (await eng.respond(LONG)).phase == "depth"
    assert (await eng.respond(LONG)).phase == "close"


async def test_an_old_state_without_the_new_fields_loads():
    s = state_in("depth", 2).model_dump(mode="json")
    del s["own_work_answers"], s["last_own_work"]
    from app.interview.state import InterviewState

    assert InterviewState.model_validate(s).own_work_answers == 0


# --- 4. an email that arrives as a fact ---


async def test_a_valid_email_covers_its_topic_when_the_model_does_not_list_it():
    from tests.unit.test_engine import ALL

    eng, _ = make([decision(facts={"email": "dana@example.com."})], prof=profile(email=None),
                  state=state_in("opening", covered_topics=ALL))  # fmt: skip
    await eng.respond("It is dana@example.com.")
    assert eng.state.facts["email"] == "dana@example.com"
    assert "email" in eng.state.covered_topics
    eng, _ = make([decision(facts={"email": "dana at home"})], prof=profile(email=None),
                  state=state_in("opening", covered_topics=ALL))  # fmt: skip
    await eng.respond("dana at home")
    assert "email" not in eng.state.covered_topics


# --- 5. closing early in the opening and in narrowing ---


async def test_a_closing_reply_in_the_opening_is_a_fault_with_its_own_text():
    eng, llm = make([decision(CLOSING), decision("Where are you based?")])
    turn = await eng.respond(LONG)
    assert (turn.text, turn.phase) == ("Where are you based?", "opening")
    assert "too early to close" in note(llm) and "topic" in note(llm)
    assert "must-have" not in note(llm).splitlines()[-1]


async def test_a_closing_reply_in_narrowing_is_a_fault_with_its_own_text():
    eng, llm = make([decision(CLOSING), decision("Have you run streaming jobs?")],
                    state=state_in("narrowing", 4), roles=views(4), **far())  # fmt: skip
    assert (await eng.respond(LONG)).text == "Have you run streaming jobs?"
    last = note(llm).splitlines()[-1]
    assert "too early to close" in last and "roles need" in last and "topic" not in last


async def test_closing_in_depth_keeps_its_text():
    eng, llm = make([decision(CLOSING), decision("How was that?")],
                    state=state_in("depth", 2, depth_answers=1), roles=views(2))  # fmt: skip
    await eng.respond(LONG)
    assert "Ask about a must-have that is not asked about yet" in note(llm).splitlines()[-1]


async def test_the_opening_without_a_role_asks_the_no_role_question_after_the_last_topic():
    left = ["work_authorization", "location_work_model", "pay_expectation", "availability"]
    start = state_in("opening", 3, roles_in_play=[], covered_topics=left)
    eng, llm = make([decision()], state=start, roles=views(3), **far())
    await eng.respond(LONG)
    told = note(llm)
    assert messages.PHASE_NOTES["no_role"] in told
    assert "question about their work instead" not in told and "Topics left" in told


async def test_the_opening_with_roles_keeps_its_sentence():
    eng, llm = make([decision()], state=state_in("opening", 3), roles=views(3), **far())
    await eng.respond(LONG)
    assert "question about their work instead" in note(llm)
    assert messages.PHASE_NOTES["no_role"] not in note(llm)


# --- 6. "field" in the prompt ---


def test_the_prompt_says_that_studies_and_own_projects_are_not_another_field():
    text = " ".join(Path(messages.PROMPT_PATH).read_text().split())
    assert "Studies, a bootcamp or own projects in data or software count as such work" in text
    assert 'so "field" is not used then' in text


# --- final fixes: what the notes say, and a second half without a comma ---


@pytest.mark.parametrize(
    "reply",
    ["What did you write in the report and who used it?", "What did you build and why?",
     "How did it work and what changed?", "What did you build there and did they use it?",
     "Tell me what you did in it and how it works.", "What did you own and is it still in use?"],
)  # fmt: skip
async def test_a_second_half_needs_no_comma_on_an_own_work_turn(reply):
    start = state_in("narrowing", 4, last_asked=ELSEWHERE)
    eng, llm = make([decision(reply), decision("Who used it?")], state=start, roles=views(4),
                    **far())  # fmt: skip
    assert (await eng.respond(NO)).text == "Who used it?"
    assert "joins two" in note(llm)


@pytest.mark.parametrize(
    "reply",
    ["What did you and your team build?", "Who did the cleaning and loading there?",
     "How do you and the analysts notice that a number is wrong?",
     "How do you decide what goes in and what stays out?",
     "Okay, and who is it for?"],
)  # fmt: skip
async def test_one_question_with_an_and_in_it_passes_on_an_own_work_turn(reply):
    start = state_in("narrowing", 4, last_asked=ELSEWHERE)
    eng, llm = make([decision(reply)], state=start, roles=views(4), **far())
    assert (await eng.respond(NO)).text == reply
    assert len(llm.calls) == 1


async def test_the_opening_is_not_told_to_dig_when_no_must_have_is_open():
    known = asked_all(0) + asked_all(1)
    start = state_in("opening", 2, must_haves_asked=known)
    eng, llm = make([decision()], state=start, roles=views(2))
    await eng.respond(LONG)
    assert "Topics left" in note(llm)
    assert "Open must-haves" not in note(llm) and "concrete detail" not in note(llm)


async def test_the_first_own_work_question_does_not_claim_an_earlier_one():
    """Every opening topic is covered and every must-have was told already."""
    start = state_in("opening", 2, covered_topics=list(OPENING_TOPICS),
                     must_haves_asked=asked_all(0) + asked_all(1))  # fmt: skip
    eng, llm = make([decision(), decision()], state=start, roles=views(2))
    await eng.respond(LONG)
    assert messages.OWN_WORK in note(llm) and messages.OTHER_WORK not in note(llm)
    await eng.respond(LONG)  # now it is true
    assert messages.OWN_WORK in note(llm) and messages.OTHER_WORK in note(llm)


async def test_after_a_neutral_line_the_last_question_was_not_about_their_own_work():
    start = state_in("depth", 2, must_haves_asked=asked_all(0) + asked_all(1),
                     last_own_work=True)  # fmt: skip
    eng, llm = make([LLMError("down"), decision()], state=start, roles=views(2))
    await eng.respond(LONG)
    await eng.respond(LONG)
    assert messages.OWN_WORK in note(llm) and messages.OTHER_WORK not in note(llm)


def test_no_prompt_asks_for_what_the_own_work_note_rules_out():
    prompt = messages.PROMPT_PATH.read_text()
    own = " ".join(prompt[prompt.index("Their own work.") :].split("\n\n")[0].split())
    assert "hardest" not in own and "from memory" in own
    s = state_in("narrowing", 4)
    d = decision("Have you run clusters?", must_haves_asked=["M7"])
    (fault,) = find_faults(
        d, s, [], own_work=True, keys={"M7": f"{IDS[2]}:0"}, cannot_say=False,
        explain_roles=False, may_close=False, auth_settled=False, askable=set(),
        open_must_haves="", closest={IDS[0]},
    )  # fmt: skip
    assert "new concrete detail" not in fault.told and "from memory" in fault.told
