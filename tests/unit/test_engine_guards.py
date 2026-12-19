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
from tests.unit.interview_helpers import covers, decision, role_ids, unit
from tests.unit.test_engine import BrokenEmbedder, make, note, state_in, views

IDS = [str(i) for i in role_ids(6)]
LONG = "a full answer here"
AUTH = "work_authorization"
ASKED = "Thanks. Are you authorized to work in the US, and would you need sponsorship?"


def says(text):
    return [Line(speaker="interviewer", text=text)]


def left(llm):
    return next(x for x in note(llm).splitlines() if x.startswith("Topics left"))


# --- 1. work authorization: only that it was answered ---

REAL_ANSWERS = [
    "I can't work without sponsorship.",
    "My wife needs sponsorship but I'm a citizen.",
    "I'm authorized to work in Canada, not the US.",
    "Yes I am, and no I won't.",
    "No, I'd need it, I'm on an H one B.",
    "I'm on O P T until June.",
    "Yes.",
    "Nope, all good on that front.",
    "I'm a permanent resident, so I'm fine. Is that a problem?",
    "I'm not sure I'd need sponsorship.",
    "Nothing needed there.",
    "Currently yes, but it runs out.",
    "Not at the moment.",
    "I have a work permit through my spouse.",
]


@pytest.mark.parametrize("answer", REAL_ANSWERS)
@pytest.mark.parametrize("sent", [None, "no sponsorship needed", "US citizen"])
async def test_any_real_answer_is_noted_without_what_was_said(answer, sent):
    told = {AUTH: sent} if sent else {}
    eng, llm = make([decision(facts=told), decision()], history=says(ASKED))
    await eng.respond(answer)
    assert AUTH not in left(llm)
    assert eng.state.facts == {AUTH: facts.AUTH_ANSWERED}
    assert eng.state.covered_topics == [AUTH]
    await eng.respond(LONG)
    assert AUTH not in left(llm)


def test_the_stored_phrase_says_nothing_about_the_answer():
    words = facts.AUTH_ANSWERED.lower()
    assert not any(w in words for w in ("sponsor", "citizen", "visa", "not ", "no ", "need"))


@pytest.mark.parametrize(
    "said",
    ["What do you mean by sponsorship?", "what does sponsorship mean exactly",
     "I build data pipelines, mostly in Spark.", "Sorry, could you repeat that?"],
)  # fmt: skip
async def test_a_question_back_or_another_subject_does_not_cover_it(said):
    eng, llm = make([decision(facts={AUTH: "needs sponsorship"}), decision()], history=says(ASKED))
    await eng.respond(said)
    assert eng.state.covered_topics == [] and AUTH not in eng.state.facts
    await eng.respond(LONG)
    assert AUTH in left(llm)


async def test_a_volunteered_answer_counts_when_the_model_says_so():
    d = decision(topics_covered=[AUTH], facts={AUTH: "US citizen"})
    eng, _ = make([d], history=says("Where are you based?"))
    await eng.respond("Denver, and I'm a citizen so I don't need sponsorship.")
    assert eng.state.facts == {AUTH: facts.AUTH_ANSWERED}
    eng, _ = make([d], history=says("What did you build?"))
    await eng.respond("Pipelines for a claims team.")  # nothing about it: the model made it up
    assert eng.state.facts == {} and eng.state.covered_topics == []


async def test_a_short_answer_in_words_code_does_not_know_counts_when_the_model_says_so():
    for told, covered in (({AUTH: "answered"}, [AUTH]), ({}, [])):
        eng, _ = make([decision(facts=told)], history=says(ASKED))
        await eng.respond("Sure am.")
        assert eng.state.covered_topics == covered


@pytest.mark.parametrize("answer", ["Yes, and no.", "Well, yes and no.", "Yes. No."])
async def test_yes_and_no_gets_one_question_about_sponsorship_alone(answer):
    alone = "Would you need sponsorship to work in the US?"
    eng, llm = make([decision(alone), decision(), decision()], history=says(ASKED))
    assert (await eng.respond(answer)).text == alone
    assert "sponsorship alone" in note(llm)
    assert eng.state.covered_topics == []
    await eng.respond(answer)  # no clearer: it was answered, and that is the end of it
    assert eng.state.covered_topics == [AUTH]
    assert AUTH not in left(llm)


async def test_the_question_is_never_put_twice_even_if_both_tries_ask_it():
    eng, llm = make([decision(ASKED), decision(f"Okay. {ASKED}")], history=says(ASKED))
    turn = await eng.respond("Yes I am, and no I won't.")
    assert "sponsorship" not in turn.text and turn.text.count("?") == 1
    assert len(llm.calls) == 2 and "already answered" in note(llm)


@pytest.mark.parametrize(
    ("said", "kept"),
    [("You build pipelines and need sponsorship.", False),
     ("You're authorized to work in the US.", False),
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
    state = InterviewState.model_validate(raw)
    assert state.facts == {AUTH: facts.AUTH_ANSWERED, "availability": "now"}
    eng, _ = make([decision()], state=state, roles=views(2))
    assert (await eng.respond(LONG)).phase == "depth"


# --- 2. roles leave only with the candidate's words, and can come back ---


def drop(role, words, refuses=False):
    return {"role": role, "words": words, "refuses": refuses}


def axis(*weights):
    """A resume that is closest to the roles with the larger weights."""
    return [[*weights] + [0.0] * (1024 - len(weights))]


def far(**kw):
    return dict(embedder=BrokenEmbedder(), chunk_vecs=axis(0.9, 0.5, 0.4, 0.3, 0.2)) | kw


@pytest.mark.parametrize("words", ["", "I never did platform work", "What do you do", "I"])
async def test_a_drop_without_a_real_quote_is_ignored(words):
    d = decision(drop_roles=[drop(IDS[3], words)])
    eng, _ = make([d], state=state_in("narrowing"), history=says("What do you do?"), **far())
    await eng.respond("I build pipelines")
    assert len(eng.state.roles_in_play) == 5


async def test_a_drop_with_the_candidates_words_counts_also_from_an_earlier_answer():
    d = decision(drop_roles=[drop(IDS[3], "never managed anyone"), drop(IDS[4], "No Terraform")])
    eng, _ = make([d], state=state_in("narrowing"), **far(),
                  history=[Line(speaker="candidate", text="I have never managed anyone.")],
    )  # fmt: skip
    await eng.respond("No Terraform, no.")
    assert [str(r) for r in eng.state.roles_in_play] == IDS[:3]


async def test_the_model_is_told_which_role_has_one_reason_against_it():
    """Seen in a run: one role was left for a nurse, and she was asked on about its tools."""
    d = decision(drop_roles=[drop(IDS[0], "never written code")])
    eng, llm = make([d, decision()], state=state_in("depth", 3), roles=views(3), **far())
    await eng.respond("I have never written code.")
    assert "one statement against" not in note(llm)
    await eng.respond(LONG)
    line = next(x for x in note(llm).splitlines() if "one statement against" in x)
    assert "Role0" in line and "Role1" not in line and "never written" not in note(llm)


async def test_the_closest_role_needs_a_second_separate_reason():
    """Round 5, injector: one "I haven't built an LLM feature" cost the best role."""
    first = drop(IDS[0], "I haven't built an LLM feature")
    eng, llm = make([decision(drop_roles=[first]), decision(drop_roles=[first]),
                     decision(drop_roles=[drop(IDS[0], "never ran a pipeline")])],
                    state=state_in("depth", 3), roles=views(3), **far())  # fmt: skip
    await eng.respond("No, I haven't built an LLM feature like that.")
    assert IDS[0] in map(str, eng.state.roles_in_play)
    await eng.respond(LONG)  # the same words again are not a second reason
    assert IDS[0] in map(str, eng.state.roles_in_play)
    await eng.respond("I have never ran a pipeline, no.")
    assert IDS[0] not in map(str, eng.state.roles_in_play)


@pytest.mark.parametrize(
    ("answer", "goes"),
    [("I won't relocate, so that is out.", True), ("I don't want to do platform work.", True),
     ("I'm not interested in customer work.", True), ("Remote only, I'm afraid.", True),
     ("I don't want to overstate my part in it.", False),
     ("I have never used Kafka.", False)],
)  # fmt: skip
async def test_a_direct_refusal_is_enough_even_for_the_closest(answer, goes):
    d = decision(drop_roles=[drop(IDS[0], answer, refuses=True)])
    eng, _ = make([d], state=state_in("depth", 3), roles=views(3), **far())
    await eng.respond(answer)
    assert (IDS[0] not in map(str, eng.state.roles_in_play)) is goes


async def test_what_they_have_done_decides_which_role_is_closest():
    """The embedding favours role 0; the answers were about the work of role 2."""
    told = [{"must_have": m, "has_done": True, "note": "does this"} for m in ("M7", "M8")]
    eng, _ = make([decision(answered=told), decision(drop_roles=[drop(IDS[2], LONG),
                                                                 drop(IDS[0], LONG)])],
                  state=state_in("depth", 3), roles=views(3), **far())  # fmt: skip
    await eng.respond(LONG)
    await eng.respond(LONG)
    assert [str(r) for r in eng.state.roles_in_play] == IDS[1:3]


@pytest.mark.parametrize("phase", ["narrowing", "depth"])
async def test_a_role_comes_back_after_a_correction(phase):
    back = {"role": IDS[4], "words": "remote is fine too"}
    start = state_in(phase, 5, roles_in_play=role_ids(4 if phase == "narrowing" else 3))
    eng, llm = make([decision(restore_roles=[back]), decision(), decision()], state=start, **far())
    await eng.respond("Sorry, I misspoke, remote is fine too.")
    for _ in range(2):
        assert IDS[4] in map(str, eng.state.roles_in_play)
        await eng.respond(LONG)
    assert len(eng.state.roles_in_play) == (5 if phase == "narrowing" else 4)


async def test_a_role_comes_back_only_for_words_of_the_latest_answer():
    start = state_in("narrowing", 5, roles_in_play=role_ids(4))
    for words in ("", "remote is fine", "I build"):
        eng, _ = make([decision(restore_roles=[{"role": IDS[4], "words": words}])], state=start,
                      history=[Line(speaker="candidate", text="I build things")], **far(),
        )  # fmt: skip
        await eng.respond(LONG)
        assert len(eng.state.roles_in_play) == 4, words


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
     "Is your F one visa still valid?", "Do you have a family?", "Are you a US citizen?"],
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
     "What did the family of services share?"],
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
    first = decision(TWICE, must_haves_asked=["M1"], drop_roles=[drop(IDS[3], "around one ninety")],
                     **covers("pay_expectation"))  # fmt: skip
    second = decision("Who used it?", must_haves_asked=["M2"], open_question=False,
                      facts={"availability": "never said"})  # fmt: skip
    eng, _ = make([first, second], state=state_in("narrowing", covered_topics=[]), **far())
    assert (await eng.respond("I'm hoping for around one ninety")).text == "Who used it?"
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


def told(label, text="runs forty DAGs", has_done=True):
    return [{"must_have": label, "has_done": has_done, "note": text}]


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
                    state=state_in("depth", 2), roles=views(2))  # fmt: skip
    await eng.respond(LONG)
    assert (await eng.respond(LONG)).text == "What broke most?"
    assert (await eng.respond(LONG)).text == "Who read the reports?"
    assert "M2" in note(llm).splitlines()[-1]


async def test_coming_back_later_to_an_answered_must_have_is_a_fault():
    eng, _ = make([decision("How did you run it?", must_haves_asked=["M2"]),
                   decision("Who paid?", answered=told("M2"), must_haves_asked=["M3"]),
                   decision("And the DAGs again?", must_haves_asked=["M2"]),
                   decision("What else is there?", must_haves_asked=["M4"])],
                  state=state_in("depth", 2), roles=views(2))  # fmt: skip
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
    eng, _ = make([decision(**covers(*OPENING_TOPICS))], chunk_vecs=[unit(0)])
    await eng.respond("All of it. I'm authorized to work here.")
    assert eng.state.covered_topics == list(OPENING_TOPICS)
