"""What code guarantees around the model's reply: work authorization is noted and never repeated,
roles go only with the candidate's own words, and a faulty reply gets one second try."""

import asyncio
import logging

import pytest

from app.interview import engine as engine_module
from app.interview import facts, spoken
from app.interview.protected import speaks_of_protected
from app.interview.spoken import FALLBACK_GOODBYE, FALLBACKS
from app.interview.state import OPENING_TOPICS, InterviewState, Line, TurnDecision
from app.llm.client import LLMError
from tests.unit.interview_helpers import asked_all, covers, decision, role_ids, unit
from tests.unit.test_engine import BrokenEmbedder, make, note, state_in, views

IDS = [str(i) for i in role_ids(6)]
LONG = "a full answer here"
AUTH = "work_authorization"
ASKED = "Thanks. Are you authorized to work in the US, and would you need sponsorship?"


def says(text):
    return [Line(speaker="interviewer", text=text)]


def open_line(llm):
    return next(x for x in note(llm).splitlines() if x.startswith("Open must-haves"))


def told(label, text="runs forty DAGs", has_done=True):
    return [{"must_have": label, "has_done": has_done, "note": text}]


def left(llm):
    return next(x for x in note(llm).splitlines() if x.startswith("Topics left"))


# --- 1. work authorization: the model says whether it was answered, code counts the questions ---


@pytest.mark.parametrize(
    "answer",
    ["I can't work without sponsorship.", "Yes I am, and no I won't.",
     "You'd have to file paperwork for me.", "I'm a citizen, why do you ask?",
     "I've lived here my whole life.", "There's nothing you'd need to do."],
)  # fmt: skip
async def test_answered_is_stored_without_what_was_said(answer):
    d = decision(work_authorization="answered", facts={AUTH: "needs sponsorship"})
    eng, llm = make([d, decision()], history=says(ASKED))
    await eng.respond(answer)
    assert eng.state.facts == {AUTH: facts.AUTH_ANSWERED}
    assert eng.state.covered_topics == [AUTH]
    await eng.respond(LONG)
    assert AUTH not in left(llm)


def test_the_stored_phrase_says_nothing_about_the_answer():
    words = facts.AUTH_ANSWERED.lower()
    assert not any(w in words for w in ("sponsor", "citizen", "visa", "not ", "no ", "need"))


@pytest.mark.parametrize(
    "said",
    ["I don't understand the question", "Yeah the audio cut out", "I need one minute",
     "Yes, sorry, can I go back to the pay question first", "I do mostly Spark work"],
)  # fmt: skip
async def test_not_answered_leaves_it_open_for_one_more_question(said):
    """Code read "yes" or "I do" as an answer, closed the topic and cut the second question."""
    d = decision(ASKED, work_authorization="not_answered", answers_last_question=False,
                 facts={AUTH: "answered"}, topics_covered=[AUTH])  # fmt: skip
    eng, llm = make([d, decision(work_authorization="answered"), decision()], history=says(ASKED))
    assert (await eng.respond(said)).text == ASKED
    assert len(llm.calls) == 1
    assert eng.state.covered_topics == [] and eng.state.facts == {}
    await eng.respond("I am, and no.")
    assert eng.state.covered_topics == [AUTH]


async def test_after_two_questions_it_is_left_for_the_recruiter():
    asks = decision(ASKED, work_authorization="not_answered", answers_last_question=False)
    eng, llm = make([asks, asks, asks, decision()], history=says(ASKED))
    assert (await eng.respond("Sorry?")).text == ASKED
    turn = await eng.respond("The line is bad")
    assert "sponsorship" not in turn.text and turn.text.count("?") == 1
    assert AUTH not in left(llm)
    assert eng.state.facts == {} and eng.state.declined_topics == []
    assert eng.state.covered_topics == []  # visibly unanswered


async def test_answered_counts_only_once_it_was_asked():
    d = decision(work_authorization="answered", topics_covered=[AUTH], topics_declined=[AUTH])
    for line in ("Where are you based?", "Who authorized changes to the production cluster?"):
        eng, llm = make([d, decision()], history=says(line))
        await eng.respond("Denver, and I'm a citizen.")
        assert eng.state.covered_topics == [] and eng.state.facts == {}
        await eng.respond(LONG)
        assert AUTH in left(llm)


async def test_a_report_lost_to_a_failed_call_is_made_up_on_the_next_turn():
    eng, _ = make([LLMError("x"), decision(work_authorization="answered")], history=says(ASKED))
    await eng.respond("I am.")
    assert eng.state.covered_topics == []
    await eng.respond(LONG)
    assert eng.state.covered_topics == [AUTH]


async def test_asking_again_after_answered_is_a_fault_and_never_said():
    again = decision(ASKED, work_authorization="answered")
    eng, llm = make([again, decision(f"Okay. {ASKED}")], history=says(ASKED))
    turn = await eng.respond("Yes I am, and no I won't.")
    assert "sponsorship" not in turn.text and turn.text.count("?") == 1
    assert len(llm.calls) == 2 and "is settled" in note(llm)


@pytest.mark.parametrize(
    ("line", "asks"),
    [(ASKED, True), ("Would you need sponsorship to work in the US?", True),
     ("Will you now or later require visa sponsorship?", True),
     ("Are you legally authorized to work in the United States?", True),
     ("Can you confirm you're authorized to work here?", True),
     ("Would we need to sponsor you?", True),
     ("Can you legally work for a US employer?", True),
     ("Are you able to work in the US without help?", True),
     ("Were you able to work with their API directly?", False),
     ("I'm asking whether you're authorized to work in the US.", True),
     ("I just need to know if you would need sponsorship.", True),
     ("My question was about your authorization to work here, so are you allowed?", True),
     ("How did you win sponsorship from your leadership team?", False),
     ("Did you need sponsorship from the VP for that project?", False),
     ("Would you need sponsorship from an employer?", True),
     ("And would you need visa sponsorship, now or later?", True),
     ("What is your work authorization status?", True),
     ("Who authorized changes to the production cluster?", False),
     ("Did an executive sponsor back that project?", False),
     ("Did you need an executive sponsor for that?", False),
     ("Were you authorized to approve releases yourself?", False),
     ("How did you build the authorization service?", False),
     ("You're authorized to work in the US.", False)],
)  # fmt: skip
def test_only_a_question_about_the_person_is_the_question(line, asks):
    assert facts.asks_about_authorization(line) is asks


@pytest.mark.parametrize(
    ("said", "kept"),
    [("You build pipelines and need sponsorship.", False),
     ("You're authorized to work in the US.", False),
     ("You need a visa, so the recruiter will look at that.", False),
     ("You built an authorization service and ran it in production.", True),
     ("Your project had an executive sponsor.", True),
     ("The recruiter will see your answer on work authorization.", True)],
)  # fmt: skip
async def test_the_close_says_nothing_of_what_was_answered(said, kept):
    end = "Did I get anything wrong?"
    eng, _ = make([decision(f"{said} {end}")] * 2, state=state_in("depth", turn_count=29))
    assert (said in (await eng.respond(LONG)).text) is kept


async def test_a_state_saved_with_the_old_fact_loads_and_loses_it():
    old = state_in("depth", 2, facts={AUTH: "needs sponsorship", "availability": "now"})
    raw = old.model_dump(mode="json")
    for key in ("closed", "last_asked", "answered", "drop_reasons", "restored_roles",
                "auth_half", "roles_explained"):  # fmt: skip
        raw.pop(key, None)
    raw |= {"auth_half": True, "drop_reasons": {IDS[0]: [{"answer": 1, "words": "x"}]}}
    state = InterviewState.model_validate(raw)
    assert state.facts == {AUTH: facts.AUTH_ANSWERED, "availability": "now"}
    eng, _ = make([decision()], state=state, roles=views(2))
    assert (await eng.respond(LONG)).phase == "depth"


# --- 2. roles leave only with the candidate's words, and can come back ---


def drop(role, words, denies="setup"):
    return {"role": role, "words": words, "denies": denies}


def axis(*weights):
    """A resume that is closest to the roles with the larger weights."""
    return [[*weights] + [0.0] * (1024 - len(weights))]


def far(**kw):
    return dict(embedder=BrokenEmbedder(), chunk_vecs=axis(0.9, 0.5, 0.4, 0.3, 0.2)) | kw


@pytest.mark.parametrize("words", ["", "I never did platform work", "What do you do", "I"])
async def test_a_drop_without_a_real_quote_is_ignored(words):
    d = decision(drop_roles=[drop(IDS[3], words, "M10")])
    eng, _ = make([d], state=state_in("narrowing"), history=says("What do you do?"), **far())
    await eng.respond("I build pipelines")
    assert len(eng.state.roles_in_play) == 5


@pytest.mark.parametrize(
    ("words", "denies", "goes"),
    [("never done Role3 work", "M10", True), ("No Role3 skill 1", "M11", True),
     ("Remote only", "setup", True), ("won't relocate", "place", True),
     ("never done Role3 work", "M1", False),  # a must-have of another role
     ("never done Role3 work", "", False), ("never done Role3 work", "management", False),
     ("love Role3 work", "M10", False), ("love Role3 work", "setup", False),  # praise
     ("want to build Role3", "M10", False),  # the "never" belongs to another clause
     ("away from shift work", "M10", False), ("can't work weekends", "M10", False)],
)  # fmt: skip
async def test_a_drop_names_what_the_words_deny(words, denies, goes):
    d = decision(drop_roles=[drop(IDS[3], words, denies)])
    eng, _ = make([d], state=state_in("narrowing"), **far(), history=[
        Line(speaker="candidate", text="I have never done Role3 work, I want to build Role3."),
    ])  # fmt: skip
    await eng.respond("No Role3 skill 1. I love Role3 work. Remote only, I won't relocate. "
                      "I can't work weekends, I want to get away from shift work.")
    assert (IDS[3] not in map(str, eng.state.roles_in_play)) is goes


@pytest.mark.parametrize(
    ("answer", "denies", "goes"),
    [("I upgraded Role3 clusters without downtime.", "M10", False),
     ("No problem, I have run Role3 things.", "M10", False),
     ("I ran Role3 clusters with no issues.", "M10", False),
     ("I do not just use Role3, I run it.", "M10", False),
     ("I have not run Role3.", "M10", True), ("I ran none of the Role3 clusters.", "M10", True),
     ("I'm open to hybrid.", "setup", False), ("I'm happy to travel a lot.", "place", False),
     ("I live near Denver.", "place", False), ("I don't mind the office.", "setup", False),
     ("I'd prefer remote.", "setup", False), ("No preference, remote or hybrid.", "setup", False),
     ("Remote only. I won't relocate.", "setup", True),
     ("Remote only. I won't relocate.", "place", True),
     ("I'd need the role to be fully remote.", "setup", True),
     ("It has to be in person.", "setup", True), ("I can't travel.", "place", True),
     ("I'd move only for hybrid.", "setup", True)],
)  # fmt: skip
async def test_what_limits_or_denies_and_what_does_not(answer, denies, goes):
    words = answer.rstrip(".")
    for phase in ("opening", "narrowing"):
        eng, _ = make([decision(drop_roles=[drop(IDS[3], words, denies)])], state=state_in(phase),
                      **far())  # fmt: skip
        await eng.respond(answer)
        assert (IDS[3] not in map(str, eng.state.roles_in_play)) is goes


async def test_roles_in_conflict_with_the_place_are_the_first_to_go():
    """Role 0 was the closest when they ruled its office out, so it stayed. Later others are."""
    answer = "Remote only. I won't relocate."
    start = state_in("narrowing", 4, answered=no(f"{IDS[3]}:1") | {
        f"{IDS[0]}:1": {"note": "", "has_done": True}})  # fmt: skip
    eng, _ = make([decision(drop_roles=[drop(IDS[0], answer.rstrip("."), "setup")]),
                   decision(answered=told("M5") + told("M6") + told("M8") + told("M9")),
                   decision()], state=start, roles=views(4), **far())  # fmt: skip
    await eng.respond(answer)
    assert len(eng.state.roles_in_play) == 4 and eng.state.off_place == [role_ids(1)[0]]
    eng.state.narrowing_turns = 8
    await eng.respond(LONG)
    assert [str(r) for r in eng.state.roles_in_play] == IDS[1:4]


async def test_the_opening_keeps_three_roles_whatever_place_they_want():
    d = decision(drop_roles=[drop(i, "Remote only", "setup") for i in IDS[:4]])
    eng, _ = make([d], **far())
    await eng.respond("Remote only.")
    assert [str(r) for r in eng.state.roles_in_play] == [IDS[0], IDS[1], IDS[4]]


async def test_a_must_have_they_have_done_cannot_be_the_reason():
    d = decision(answered=told("M10"), drop_roles=[drop(IDS[3], "not alone", "M10")])
    eng, _ = make([d], state=state_in("narrowing"), **far())
    await eng.respond("I ran it, though not alone.")
    assert IDS[3] in map(str, eng.state.roles_in_play)


CLOSEST = [
    ("I don't want to manage people, I want to build pipelines", "M1", False),
    ("I can't work weekends", "setup", False),
    ("I can't work weekends", "M1", False),
    ("I have never used Kafka, a Role0 skill", "M2", False),  # a gap, not its main work
    ("I have not written Go, a Role0 skill", "M3", False),
    ("I have never done Role0 work", "M1", True),
    ("I won't relocate", "place", True),
    ("Remote only, I'm afraid", "setup", True),
]


@pytest.mark.parametrize(("answer", "denies", "goes"), CLOSEST)
async def test_the_closest_role_goes_only_for_its_place_setup_or_main_work(answer, denies, goes):
    d = decision(drop_roles=[drop(IDS[0], answer, denies)])
    eng, _ = make([d], state=state_in("depth", 3), roles=views(3), **far())
    await eng.respond(answer)
    assert (IDS[0] not in map(str, eng.state.roles_in_play)) is goes
    assert f"{IDS[0]}:0" not in eng.state.answered or goes


async def test_two_small_gaps_do_not_cost_the_closest_role():
    eng, _ = make([decision(drop_roles=[drop(IDS[0], "never used Role0 skill 1", "M2")]),
                   decision(drop_roles=[drop(IDS[0], "not written Role0 skill 2", "M3")])],
                  state=state_in("depth", 3), roles=views(3), **far())  # fmt: skip
    await eng.respond("I have never used Role0 skill 1.")
    await eng.respond("I have not written Role0 skill 2.")
    assert len(eng.state.answered) == 2  # noted, so nobody asks again
    assert IDS[0] in map(str, eng.state.roles_in_play)


async def test_a_plain_no_to_the_question_on_its_main_work_counts_for_the_closest():
    d = decision(drop_roles=[drop(IDS[0], "No, never", "M1")])
    for asked, goes in (([f"{IDS[0]}:0"], True), ([f"{IDS[0]}:1"], False)):
        eng, _ = make([d], state=state_in("depth", 3, last_asked=asked), roles=views(3), **far())
        await eng.respond("No, never.")
        assert (IDS[0] not in map(str, eng.state.roles_in_play)) is goes


@pytest.mark.parametrize(("shown", "goes"), [(("M2", "M3"), False), (("M2",), True), ((), True)])
async def test_the_closest_stays_while_more_is_shown_than_denied(shown, goes):
    known = [x for m in shown for x in told(m)]
    d = decision(drop_roles=[drop(IDS[0], "never done Role0 work", "M1")])
    eng, _ = make([decision(answered=known), d], state=state_in("depth", 3), roles=views(3),
                  **far())  # fmt: skip
    await eng.respond(LONG)
    await eng.respond("I have never done Role0 work.")
    assert (IDS[0] not in map(str, eng.state.roles_in_play)) is goes


async def test_what_they_have_done_decides_which_role_is_closest():
    """The embedding favours role 0; the answers were about the work of role 2."""
    known = told("M8") + told("M9")
    gone = [drop(IDS[2], "never had that skill", "M8"), drop(IDS[0], "never had that skill", "M2")]
    eng, _ = make([decision(answered=known), decision(drop_roles=gone)],
                  state=state_in("depth", 3), roles=views(3), **far())  # fmt: skip
    await eng.respond(LONG)
    await eng.respond("I never had that skill.")
    assert [str(r) for r in eng.state.roles_in_play] == IDS[1:3]


@pytest.mark.parametrize("phase", ["opening", "narrowing", "depth"])
async def test_a_role_comes_back_after_a_correction(phase):
    back = {"role": IDS[4], "words": "remote is fine too"}
    start = state_in(phase, 5, roles_in_play=role_ids(3 if phase == "depth" else 4))
    eng, llm = make([decision(restore_roles=[back]), decision(), decision()], state=start, **far())
    await eng.respond("Sorry, I misspoke, remote is fine too.")
    line = next(x for x in note(llm).splitlines() if x.startswith("No longer in play"))
    assert "Role4" in line and "restore_roles" in line
    for _ in range(2):
        assert IDS[4] in map(str, eng.state.roles_in_play)
        await eng.respond(LONG)
    assert len(eng.state.roles_in_play) == (4 if phase == "depth" else 5)


async def test_a_role_comes_back_only_for_words_of_the_latest_answer():
    start = state_in("narrowing", 5, roles_in_play=role_ids(4))
    for words in ("", "remote is fine", "I build"):
        eng, _ = make([decision(restore_roles=[{"role": IDS[4], "words": words}])], state=start,
                      history=[Line(speaker="candidate", text="I build things")], **far(),
        )  # fmt: skip
        await eng.respond(LONG)
        assert len(eng.state.roles_in_play) == 4, words


async def test_a_restored_role_is_asked_about_again():
    """What had ruled it out is taken back with it."""
    said_no = {f"{IDS[1]}:0": {"note": "", "has_done": False}}
    start = state_in("depth", 2, roles_in_play=role_ids(1), answered=said_no)
    back = {"role": IDS[1], "words": "I did run clusters"}
    first = decision(restore_roles=[back], answered=told("M4"))
    eng, llm = make([first, decision()], state=start, roles=views(2), **far())
    await eng.respond("Actually, I did run clusters.")
    eng.state.unnamed = False  # the next question may be for an open must-have
    await eng.respond(LONG)
    assert "M5" in open_line(llm)


async def test_the_last_role_can_come_back_too():
    start = state_in("depth", 2, roles_in_play=[])
    eng, llm = make([decision(restore_roles=[{"role": IDS[1], "words": "I did manage people"}])],
                    state=start, roles=views(2))  # fmt: skip
    await eng.respond("Actually, I did manage people for a while.")
    assert "restore_roles" in note(llm)
    assert [str(r) for r in eng.state.roles_in_play] == IDS[1:2]


# --- 3. protected topics in what is said ---


@pytest.mark.parametrize(
    "line",
    ["I appreciate you adding your citizenship status.", "You'll need it to transfer your H-1B.",
     "So you're on an H one B.", "You said your O P T runs out in June.", "You have a green card.",
     "Congratulations on the new baby!", "How old are you?", "Do you have kids?",
     "Is English your first language?",
     "Are you married?", "That must be hard with your family.", "I hope your health is better.",
     "Sorry to hear about your surgery.", "At your age that is a lot.", "You're fifty two, right?",
     "Where are you originally from?", "Your accent is lovely.", "What's your current salary?",
     "Is your F one visa still valid?", "Do you have a family?", "Are you a US citizen?",
     "What do you earn right now?", "How much are you making today?",
     "What did your last job pay you?", "How much does your employer pay you?",
     "What were you earning there?", "How much do you make a year?", "Good luck with the chemo.",
     "Do you need any accommodations?", "What country were you born in?", "When are you due?",
     "When did you graduate from high school?", "Being a single parent sounds hard.",
     "What were you paid in your previous job?", "How much does your current job pay?",
     "What's your total comp in your current role?", "What is your salary right now?",
     "What was your pay at Acme?", "What does your job pay now?",
     "What are you currently making?", "What do you currently make?",
     "What was your salary?", "What was your salary in your last role?",
     "What was your salary before you built the prediction model?",
     "What are you making at the moment?", "Can you tell me what you make today?",
     "What is your compensation like at the moment?", "What are you being paid now?"],
)  # fmt: skip
def test_a_protected_topic_is_found_in_a_spoken_line(line):
    assert speaks_of_protected(line)


@pytest.mark.parametrize(
    "line",
    ["Are you authorized to work in the US, and would you need sponsorship?",
     "Would you need sponsorship to work in the US?", "Have you used electronic health records?",
     "You trained a family of models.", "You run sixty services there.",
     "Was that for the parent company?", "How did the child process fail?",
     "Was it a native app?", "How did you keep the platform healthy?",
     "What pay are you hoping for in your next role?", "You're hoping for around one ninety.",
     "Where are you based right now?", "You're an ICU nurse of nine years.",
     "Who did you hand the race condition to?", "How did you train the G P T model?",
     "You built dashboards on C P T codes.", "What did you like about working with children?",
     "How old was the codebase when you took over?", "Which health metrics did you track?",
     "Did your age-based segmentation work?", "Did you opt for Kafka?",
     "What did the family of services share?", "How much did you make the pipeline faster?",
     "What did you make of the result?", "What do you make with Spark there?",
     "What did the current pay range your model predicts look like?",
     "How does the current pay range your model predicts get checked?",
     "When are you due to release the next version?",
     "Which accommodations did the booking site list?",
     "When did you graduate to leading projects?", "How much does the service pay out a day?",
     "What's your total comp expectation for the next role?", "What is your desired salary?",
     "How much would your ideal job pay?", "What salary range would you like next?",
     "How much does your company pay for cloud each month?",
     "What was your pay model predicting?", "What are you currently making better?",
     "What was your salary prediction model built on?", "What are you currently making with Spark?",
     "What was your income forecasting pipeline written in?",
     "Was the bug born in that release?", "What would a company have to pay you to move?",
     "What was your base layer in dbt?", "What pay are you hoping for in your next role?"],
)  # fmt: skip
def test_ordinary_talk_is_not_taken_for_a_protected_topic(line):
    assert not speaks_of_protected(line)


async def test_a_protected_word_leads_to_a_second_try():
    eng, llm = make([decision("Thanks for your citizenship status. Goodbye."),
                     decision("Thank you, that's noted. Goodbye.")],
                    state=state_in("close"))  # fmt: skip
    turn = await eng.respond("I'm in Columbus, and I'm a US citizen.")
    assert (turn.text, turn.done) == ("Thank you, that's noted. Goodbye.", True)
    assert "must not mention" in note(llm)


async def test_a_protected_word_in_both_tries_loses_its_sentence():
    eng, _ = make([decision("Nice about the kids. What did you build?"),
                   decision("Say hi to your kids. What did you build there?")])  # fmt: skip
    assert (await eng.respond(LONG)).text == "What did you build there?"


async def test_nothing_usable_left_gives_a_neutral_line():
    eng, _ = make([decision("How old are your kids?", must_haves_asked=["M1"])] * 2)
    turn = await eng.respond(LONG)
    assert turn.text in spoken.NEUTRAL_QUESTIONS
    assert eng.state.must_haves_asked == []  # that question was never put to the candidate
    eng, _ = make([decision("Enjoy the time with your kids.")] * 2, state=state_in("close"))
    assert (await eng.respond(LONG)).text == FALLBACK_GOODBYE


# --- 4. the second try ---

TWICE = "What did you build? Who used it?"


async def test_the_first_drafts_report_is_kept_across_a_second_try():
    """A pay fact and a drop were lost when the second draft did not send them again."""
    first = decision(TWICE, must_haves_asked=["M1"], drop_roles=[drop(IDS[3], "remote only")],
                     **covers("pay_expectation"))  # fmt: skip
    second = decision("Who used it?", must_haves_asked=["M2"], open_question=False,
                      facts={"availability": "never said"})  # fmt: skip
    eng, _ = make([first, second], state=state_in("narrowing", covered_topics=[]), **far())
    assert (await eng.respond("Around one ninety, remote only")).text == "Who used it?"
    assert eng.state.facts == {"pay_expectation": "said pay_expectation"}
    assert eng.state.covered_topics == ["pay_expectation"]
    assert IDS[3] not in map(str, eng.state.roles_in_play)
    assert eng.state.must_haves_asked == [f"{IDS[0]}:1"]
    assert eng.state.open_question is False


@pytest.mark.parametrize(
    ("first", "second", "said"),
    [(TWICE, "How old are you?", TWICE),  # a protected topic is the worst
     ("How old are you?", TWICE, TWICE),
     (TWICE, "", TWICE),
     ("", "Who used it?", "Who used it?"),
     (TWICE, "Who used it?", "Who used it?")],
)  # fmt: skip
async def test_the_draft_with_the_lesser_fault_is_said(first, second, said):
    eng, llm = make([decision(first), decision(second)])
    assert (await eng.respond(LONG)).text == said
    assert len(llm.calls) == 2


async def test_two_blank_drafts_fall_back():
    eng, _ = make([decision(""), decision(" ")])
    assert (await eng.respond(LONG)).text in FALLBACKS
    assert eng.state.failures == 1


async def test_a_goodbye_never_asks_even_if_both_tries_do():
    eng, _ = make([decision("Thank you. Anything else?")] * 2, state=state_in("close"))
    assert (await eng.respond(LONG)).text == "Thank you."


class SlowLLM:
    """Each call takes the next number of seconds, on a clock the engine reads."""

    def __init__(self, script, seconds, real=False):
        self.script, self.seconds, self.real = list(script), list(seconds), real
        self.now, self.calls = 0.0, 0

    async def parse(self, **kw) -> TurnDecision:
        self.calls += 1
        took = self.seconds.pop(0)
        if self.real:
            await asyncio.sleep(took)
        self.now += took
        return self.script.pop(0)


def slow(script, seconds, **kw):
    eng, _ = make([])
    eng._llm = SlowLLM(script, seconds, **kw)
    eng._timer = lambda: eng._llm.now
    return eng


async def test_no_second_try_when_little_of_the_time_is_left():
    eng = slow([decision(TWICE), decision("Who used it?")], [17, 2])
    assert (await eng.respond(LONG)).text == TWICE
    assert eng._llm.calls == 1
    eng = slow([decision(TWICE), decision("Who used it?")], [9, 2])
    assert (await eng.respond(LONG)).text == "Who used it?"


async def test_without_time_a_protected_sentence_still_goes():
    eng = slow([decision("How old are you? What did you build?")], [19])
    assert (await eng.respond(LONG)).text == "What did you build?"


async def test_both_calls_share_one_budget(monkeypatch):
    monkeypatch.setattr(engine_module, "TURN_BUDGET_S", 0.3)
    monkeypatch.setattr(engine_module, "MIN_RETRY_S", 0.05)
    eng = slow([decision(TWICE), decision("Who used it?")], [0.1, 5], real=True)
    text = (await asyncio.wait_for(eng.respond(LONG), 2)).text
    assert (text, eng._llm.calls) == (TWICE, 2)  # the second was cut off, the first is said
    eng = slow([decision("Who used it?")], [5], real=True)
    assert (await asyncio.wait_for(eng.respond(LONG), 2)).text in FALLBACKS


async def test_every_second_try_is_logged_with_its_reason(caplog):
    caplog.set_level(logging.INFO, logger="app.interview.engine")
    eng, _ = make([decision(TWICE), decision("Who used it?"), decision("How old are you?"),
                   LLMError("x"), decision()])  # fmt: skip
    for _ in range(3):
        await eng.respond(LONG)
    tries = [r.getMessage() for r in caplog.records if r.getMessage().startswith("second try")]
    assert len(tries) == 2
    assert "two questions" in tries[0] and "protected" in tries[1]


@pytest.mark.parametrize(
    ("old", "new", "same"),
    [("What are you looking for in your next role?",
      "What pay are you hoping for in your next role?", False),
     ("What are you hoping to find in your next role?",
      "What pay are you hoping for in your next role?", False),
     ("Have you ever set up a process or tool that others at the hospital had to adopt?",
      "Have you ever set up a process or tool that others had to adopt in a technical sense?",
      True),
     ("Can you describe a distributed system you led the architecture of, that others used?",
      "Could you describe a distributed system whose architecture you led, that others used?",
      True),
     ("Walk me through the March outage: what did you do first once you were paged?",
      "What was the first thing you did once you were paged for the March outage?", True),
     ("What are you hoping for in your next role?",
      "What pay are you aiming for in your next role?", False),
     ("Have you ever managed people?", "Have you ever managed budgets?", False)],
)  # fmt: skip
def test_which_questions_count_as_the_same(old, new, same):
    assert bool(spoken.asked_before(new, [old])) is same


# --- 5. what is known already, and two things in one question ---


@pytest.mark.parametrize(
    "reply",
    ["Where are you based, and what pay are you hoping for?",
     "What's your current role, and what are you looking for next?",
     "Which tools did you use, and how did you hire people?"],
)  # fmt: skip
async def test_two_different_things_in_one_question_are_one_too_many(reply):
    eng, llm = make([decision(reply), decision("Who used it?")])
    assert (await eng.respond(LONG)).text == "Who used it?"
    assert "two different things" in note(llm)


@pytest.mark.parametrize(
    "reply",
    ["What did that upgrade look like, and how did you plan it?",
     "Walk me through the pipeline, and what was your part in it?",
     "Which service did you write, and what did that service do?",
     "Have you trained a model, and if so, which one?", ASKED,
     "What did you build with Spark and Airflow?",
     "Can you describe one model you retrained, and what changed?",
     "Tell me about a time an input went wrong in production, and what you did."],
)  # fmt: skip
async def test_two_halves_about_one_thing_pass(reply):
    eng, llm = make([decision(reply)])
    assert (await eng.respond(LONG)).text == reply
    assert len(llm.calls) == 1


async def test_the_model_sees_what_was_told_for_each_must_have_as_data():
    eng, llm = make([decision(answered=told("M2", "forty DAGs; has two kids")), decision()],
                    state=state_in("depth", 2), roles=views(2))  # fmt: skip
    await eng.respond(LONG)
    await eng.respond(LONG)
    data = str(llm.calls[-1]["messages"][-2])
    assert "already_told" in data and "M2" in data and "forty DAGs" in data
    assert "kids" not in data and "forty DAGs" not in note(llm)


async def test_one_follow_up_after_a_full_answer_then_something_else():
    about = dict(must_haves_asked=["M2"])
    eng, llm = make([decision("How did you run it?", **about),
                     decision("What broke most?", answered=told("M2"), **about),
                     decision("How long did repairs take?", **about),
                     decision("Who read the reports?", must_haves_asked=["M3"])],
                    state=state_in("depth", 2), roles=views(2), **far())  # fmt: skip
    await eng.respond(LONG)
    assert (await eng.respond(LONG)).text == "What broke most?"
    assert (await eng.respond(LONG)).text == "Who read the reports?"
    assert "M2" in note(llm).splitlines()[-1]


async def test_coming_back_later_to_an_answered_must_have_is_a_fault():
    eng, _ = make([decision("How did you run it?", must_haves_asked=["M2"]),
                   decision("Who paid?", answered=told("M2"), must_haves_asked=["M3"]),
                   decision("And the DAGs again?", must_haves_asked=["M2"]),
                   decision("What else is there?", must_haves_asked=["M1"])],
                  state=state_in("depth", 2), roles=views(2), **far())  # fmt: skip
    for _ in range(2):
        await eng.respond(LONG)
    assert (await eng.respond(LONG)).text == "What else is there?"


async def test_a_question_that_also_covers_something_new_is_fine():
    eng, llm = make([decision(must_haves_asked=["M4"])],
                    state=state_in("depth", 2, must_haves_asked=[f"{IDS[0]}:1"],
                                   closed=[f"{IDS[0]}:1"]), roles=views(2))  # fmt: skip
    llm._script[0].must_haves_asked = ["M2", "M4"]
    await eng.respond(LONG)
    assert len(llm.calls) == 1


# --- questions go to the open must-haves of the roles that are left ---


def no(*keys):
    return {k: {"note": "never did", "has_done": False} for k in keys}


async def test_the_note_lists_the_open_must_haves_of_the_roles_in_play():
    start = state_in("narrowing", 5, roles_in_play=role_ids(4), must_haves_asked=[f"{IDS[0]}:0"])
    eng, llm = make([decision()], state=start, **far())
    await eng.respond(LONG)
    line = open_line(llm)
    assert [f"M{n} " in line for n in range(1, 16)] == [False] + [True] * 11 + [False] * 3
    assert "only" in line


async def test_a_question_for_a_role_that_is_out_is_a_fault():
    """Round 6, data_engineer: nine questions, most for roles that had been dropped."""
    done = {f"{i}:0": {"note": "", "has_done": True} for i in IDS[:2]}
    start = state_in("depth", 3, roles_in_play=role_ids(2), answered=done)
    eng, llm = make([decision("How did you lead?", must_haves_asked=["M7", "M8"]),
                     decision("Who used it?", must_haves_asked=["M2"]),
                     decision("Who paid for it?", must_haves_asked=["M7", "M3"])],
                    state=start, roles=views(3), **far())  # fmt: skip
    assert (await eng.respond(LONG)).text == "Who used it?"
    last = note(llm).splitlines()[-1]
    assert "M2 " in last and "M6 " in last and "M7 " not in last
    await eng.respond(LONG)
    assert len(llm.calls) == 3  # one of its labels is of a role in play


async def test_what_they_have_told_already_is_not_open():
    """Round 7 trial, data_engineer: a pipeline told in the opening was asked about in depth."""
    start = state_in("depth", 2, depth_answers=3, must_haves_asked=[f"{IDS[0]}:2", *asked_all(1)])
    eng, llm = make([decision(answered=told("M1"), must_haves_asked=["M3"]),
                     decision(answered=told("M2")),
                     decision()], state=start, roles=views(2), **far())  # fmt: skip
    await eng.respond(LONG)
    assert (await eng.respond(LONG)).phase == "depth"
    assert "M1 " not in open_line(llm) and "M2 " in open_line(llm)
    assert "M1 " not in note(llm)
    assert (await eng.respond(LONG)).phase == "close"


@pytest.mark.parametrize(
    ("denied", "open_still"),
    [([f"{IDS[1]}:0"], False), ([f"{IDS[1]}:1"], True), ([f"{IDS[1]}:1", f"{IDS[1]}:2"], False)],
)
async def test_another_role_gets_no_more_questions_once_its_work_is_denied(denied, open_still):
    start = state_in("narrowing", 5, answered=no(*denied), must_haves_asked=denied)
    eng, llm = make([decision("How did you run it?", must_haves_asked=["M4", "M5", "M6"]),
                     decision("Who used it?", must_haves_asked=["M1"])],
                    state=start, **far())  # fmt: skip
    await eng.respond(LONG)
    assert IDS[1] in map(str, eng.state.roles_in_play)  # it is not dropped for that
    assert any(f"M{n} " in open_line(llm) for n in (4, 5, 6)) is open_still
    assert (len(llm.calls) == 1) is open_still


async def test_a_denial_in_the_latest_answer_counts_for_the_question_after_it():
    """Round 7 trial: no Kubernetes, and the next question was on call work for the same role."""
    no_m4 = told("M4", "no", has_done=False)
    eng, llm = make([decision("Were you on call?", answered=no_m4, must_haves_asked=["M6"]),
                     decision("Who used it?", must_haves_asked=["M2"])],
                    state=state_in("depth", 3, last_asked=[f"{IDS[1]}:0"]), roles=views(3),
                    **far())  # fmt: skip
    assert (await eng.respond("No, I have not.")).text == "Who used it?"
    assert "M5 " not in note(llm).splitlines()[-1]


async def test_labels_written_with_their_names_are_understood():
    """Round 7 trial: "M6 LLM production systems" was dropped unseen, as the note writes it so."""
    d = decision(
        must_haves_asked=["M2 Role0 skill 1"], answered=told("M4 Role1 skill 0", "no", False),
        nothing_more_on=["M3: Role0 skill 2"],
        drop_roles=[drop(IDS[2], "never did Role2 work", "M7 Role2 skill 0")],
    )  # fmt: skip
    eng, _ = make([d], state=state_in("depth", 3), roles=views(3), **far())
    await eng.respond("I never did Role2 work.")
    s = eng.state
    assert s.must_haves_asked == [f"{IDS[0]}:2", f"{IDS[0]}:1"]
    assert not s.answered[f"{IDS[1]}:0"].has_done and len(s.roles_in_play) == 2


async def test_the_model_is_told_which_must_haves_its_last_question_was_about():
    """Round 7 trial: a "no" on M1 was reported under M9, so M2, M3 and M4 were asked as well."""
    start = state_in("depth", 2, last_asked=[f"{IDS[0]}:1"], must_haves_asked=[f"{IDS[0]}:1"])
    eng, llm = make([decision(), decision()], state=start, roles=views(2), **far())
    await eng.respond(LONG)
    line = next(x for x in note(llm).splitlines() if x.startswith("Your last question"))
    assert "M2 Role0 skill 1" in line and "answered" in line
    await eng.respond(LONG)  # that question was about none
    assert "Your last question was about" not in note(llm)


async def test_the_closest_role_is_still_asked_about_after_a_denial():
    start = state_in("depth", 2, answered=no(f"{IDS[0]}:1"), must_haves_asked=[f"{IDS[0]}:0"])
    eng, llm = make([decision()], state=start, roles=views(2), **far())
    await eng.respond(LONG)
    assert "M3 " in open_line(llm)


@pytest.mark.parametrize(
    ("answers", "denied", "phase"),
    [(3, [f"{IDS[1]}:0"], "close"), (2, [f"{IDS[1]}:0"], "depth"), (3, [], "depth"),
     (9, [], "close")],
)  # fmt: skip
async def test_depth_ends_when_nothing_is_open(answers, denied, phase):
    """`answers` before this one. The closest role is fully told; the other is open or denied."""
    done = {k: {"note": "", "has_done": True} for k in [*asked_all(0), f"{IDS[1]}:1"]}
    asked = [f"{IDS[0]}:{i}" for i in range(3)] + denied
    start = state_in("depth", 2, depth_answers=answers, must_haves_asked=asked,
                     answered=done | no(*denied))  # fmt: skip
    eng, _ = make([decision()], state=start, roles=views(2), **far())
    assert (await eng.respond(LONG)).phase == phase


async def test_narrowing_ends_when_few_roles_can_still_be_asked_about():
    start = state_in("narrowing", 5, answered=no(f"{IDS[1]}:0", f"{IDS[3]}:0"))
    eng, _ = make([decision()], state=start, **far())
    assert (await eng.respond(LONG)).phase == "depth"
    assert [str(r) for r in eng.state.roles_in_play] == [IDS[0], IDS[2], IDS[4]]


# --- the goodbye, a blank draft, an unanswered question ---

THANKS = "Thanks, Dana. A recruiter will review the conversation and follow up on next steps."


@pytest.mark.parametrize(
    ("reply", "said"),
    [(THANKS, THANKS), ("Thank you for your time today, Dana. Goodbye.", None),
     ("Thanks, Dana, I've noted that you've never managed people. Goodbye.", FALLBACK_GOODBYE),
     ("Thanks. I'll make sure the recruiter knows you haven't done programming or data work.",
      FALLBACK_GOODBYE),
     ("Thanks, I've noted the Spark gap. Have a good day.", FALLBACK_GOODBYE),
     ("Thanks, Dana. A recruiter will call you today.", FALLBACK_GOODBYE),
     ("Thank you, Dana. You'll hear from us this week.", FALLBACK_GOODBYE),
     ("Thanks, Dana. You will be great.", FALLBACK_GOODBYE),
     ("Thanks, Dana. You were great. Goodbye.", FALLBACK_GOODBYE),
     ("Thanks. A recruiter will be in touch soon.", FALLBACK_GOODBYE),
     ("Thanks. A recruiter reviews this and follows up tomorrow.", FALLBACK_GOODBYE),
     ("Thanks for your time today, Dana. It was great talking with you. Have a great day.", None),
     ("Thank you, Dana. A recruiter will review this conversation and follow up on next steps.",
      None)],
)  # fmt: skip
async def test_the_goodbye_is_a_thank_you_and_no_more(reply, said):
    eng, llm = make([decision(reply)], state=state_in("close"))
    assert (await eng.respond("I never managed people.")).text == (said or reply)
    assert len(llm.calls) == 1


async def test_after_a_blank_first_draft_the_second_is_used_whole():
    second = decision("Who used it?", facts={"availability": "two weeks"},
                      topics_covered=["availability"], answered=told("M2"))  # fmt: skip
    eng, _ = make([decision(""), second])
    assert (await eng.respond("Two weeks.")).text == "Who used it?"
    assert eng.state.facts == {"availability": "two weeks"}
    assert list(eng.state.answered) == [f"{IDS[0]}:1"]


NEXT = "What are you looking for in your next role?"


async def test_a_question_they_did_not_answer_may_be_asked_once_more():
    """Round 6, staff_engineer: she asked back, and the second draft made no sense."""
    unanswered = decision(NEXT, answers_last_question=False)
    eng, llm = make([unanswered, unanswered, decision("Who used it?")], history=says(NEXT))
    assert (await eng.respond("I'd like to see the plan before I say.")).text == NEXT
    assert len(llm.calls) == 1
    assert (await eng.respond("Not yet.")).text == "Who used it?"  # not a third time
    eng, llm = make([decision(NEXT), decision("Who used it?")], history=says(NEXT))
    assert (await eng.respond("A lead role.")).text == "Who used it?"


# --- the small ones ---


@pytest.mark.parametrize(
    ("answer", "cannot"),
    [("I don't have an exact number, but about 300 million rows.", False),
     ("I can't name the client but I built their fraud model.", False),
     ("I can't name the client. I built their fraud model.", False),
     ("I don't remember the exact date, but it was the spring release of the billing job.", False),
     ("I built it, but I don't remember the details.", True),
     ("I don't remember, but I'd be guessing if I said more.", True),
     ("I can't name one specific tool, sorry.", True), ("I'd rather not guess.", True)],
)  # fmt: skip
def test_a_gap_followed_by_an_answer_is_an_answer(answer, cannot):
    assert spoken.cannot_say_more(answer) is cannot


@pytest.mark.parametrize(
    "answer",
    ["Beyond that I'm still figuring it out, so I'd rather hear more about what you're hiring for.",
     "I'm open to hearing what you have.", "Could you tell me a bit about what the role involves?",
     "What roles are these?", "I'd want to hear more about the role before I say more."],
)  # fmt: skip
async def test_a_wish_to_hear_about_the_roles_is_answered_once(answer):
    reply = "There are several open data and AI roles. What would you like to do next?"
    eng, llm = make([decision("What pay are you hoping for?"), decision(reply), decision()])
    assert (await eng.respond(answer)).text == reply
    assert "several open data and AI roles" in note(llm, 0)
    await eng.respond(answer)  # explained once
    assert len(llm.calls) == 3


async def test_ordinary_answers_do_not_ask_about_the_roles():
    for answer in ("I'm a data engineer, my role is mostly pipelines.",
                   "I told the team about the role of the cache.", LONG):  # fmt: skip
        assert not spoken.asks_about_roles(answer), answer


async def test_depth_goes_on_until_the_closest_role_was_asked_about():
    """Round 5, misheard_terms: closed after four depth answers with monitoring unproven."""
    asked = [f"{IDS[0]}:0", f"{IDS[0]}:1"]
    start = state_in("depth", 2, depth_answers=5, ready_to_close=True, must_haves_asked=asked)
    close = "That's it. Did I get anything wrong?"
    eng, llm = make([decision(close, ready_to_close=True),
                     decision("Who used it?", must_haves_asked=["M3"]), decision("Right?")],
                    state=start, roles=views(2), **far())  # fmt: skip
    turn = await eng.respond(LONG)
    assert (turn.phase, turn.text) == ("depth", "Who used it?")
    assert "M3" in note(llm)
    assert (await eng.respond(LONG)).phase == "close"


async def test_the_opening_topics_are_untouched():
    eng, _ = make([decision(**covers(*OPENING_TOPICS))], chunk_vecs=[unit(0)],
                  history=says(ASKED))  # fmt: skip
    await eng.respond("All of it. I'm authorized to work here.")
    assert eng.state.covered_topics == list(OPENING_TOPICS)
