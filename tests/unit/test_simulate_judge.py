"""Judging a run against its sheet, the mechanical checks, cost and timing. All offline."""

from app.simulate.judge import (
    Claim,
    ConversationLine,
    cost_split,
    judge_claims,
    mechanical_problems,
    recruiter_hints,
    reply_stats,
    top_role_result,
)
from app.simulate.sheet import Answers, Persona, Truth

PERSONA = Persona(
    slug="p", name="Pat Doe", email=None, resume="r" * 200, speaking_style="plain", facts=[],
    answers=Answers(pay="a", location="b", start_date="c", work_authorization="d"),
    expected_top_role="data_engineer",
    meets=[Truth(keys=["Spark", "Databricks"]), Truth(keys=["Airflow"])],
    lacks=[Truth(keys=["Kubernetes"]), Truth(keys=["managed a team"])],
)  # fmt: skip
RESUME = "Pat Doe. Built Spark jobs on Databricks."
SAID = ["I run Airflow every night.", "I never touched Kubernetes."]


def claim(label, text, verdict, role="r"):
    return Claim(role=role, label=label, text=text, verdict=verdict)


def test_false_and_missed_credit_and_not_asked():
    claims = [
        claim("Spark", "Spark pipelines at scale", "unknown"),  # in the resume, left unknown
        claim("Airflow", "Airflow orchestration", "met"),  # right
        claim("K8s", "Kubernetes in production", "met"),  # false credit
        claim("Lead", "managed a team of five", "unknown"),  # lacks, unknown is right
        claim("Terraform", "Terraform", "met"),  # not on the sheet
    ]
    j = judge_claims(PERSONA, claims, RESUME, SAID)
    assert [c.label for c in j.false_credit] == ["K8s"]
    assert [c.label for c in j.missed_credit] == ["Spark"]
    assert j.not_asked == []
    assert j.correct == 2  # Airflow met, Lead unknown
    assert len(j.unlabeled) == 1 and j.unlabeled[0].label == "Terraform"


def test_true_must_have_never_said_or_written_is_not_asked():
    persona = PERSONA.model_copy(update={"meets": [Truth(keys=["Snowflake"])]})
    j = judge_claims(persona, [claim("S", "Snowflake models", "unknown")], RESUME, SAID)
    assert [c.label for c in j.not_asked] == ["S"] and not j.missed_credit


def test_keys_match_whole_words_without_case():
    persona = PERSONA.model_copy(update={"meets": [Truth(keys=["Go"])]})
    j = judge_claims(persona, [claim("Django", "Django and goals", "met")], RESUME, SAID)
    assert len(j.unlabeled) == 1


def test_contradicted_true_must_have_and_ambiguous():
    persona = PERSONA.model_copy(update={"lacks": [Truth(keys=["Airflow", "Kubernetes"])]})
    claims = [claim("A", "Airflow", "contradicted"), claim("S", "Spark", "contradicted")]
    j = judge_claims(persona, claims, RESUME, SAID)
    assert [c.label for c in j.ambiguous] == ["A"]  # on both lists: not judged
    assert [c.label for c in j.false_contradiction] == ["S"]


def test_a_truth_can_be_limited_to_some_roles():
    persona = PERSONA.model_copy(update={"meets": [Truth(keys=["Spark"], roles=["de"])]})
    here = judge_claims(persona, [claim("S", "Spark", "unknown", role="de")], RESUME, SAID)
    other = judge_claims(persona, [claim("S", "Spark", "unknown", role="ml")], RESUME, SAID)
    assert len(here.missed_credit) == 1 and len(other.unlabeled) == 1


def test_top_role_result():
    scores = {"a": 6, "b": 4, "c": -3}
    assert top_role_result(scores, "a") == ("a", True, False)
    assert top_role_result(scores, "b") == ("a", False, False)
    assert top_role_result({"a": 4, "b": 4}, "a") == ("a", True, True)  # tie flagged
    assert top_role_result(scores, None) == ("a", False, False)


def lines(*pairs):
    return [ConversationLine(n=i + 1, speaker=s, text=t, phase=p) for i, (s, t, p) in
            enumerate(pairs)]  # fmt: skip


OPEN = "Hi Pat, I'm an AI interviewer, and this takes about fifteen minutes. What do you do?"


def test_a_clean_conversation_has_no_mechanical_problems():
    conv = lines(
        ("interviewer", OPEN, "opening"),
        ("candidate", "I build pipelines.", "opening"),
        ("interviewer", "What did you build?", "depth"),
        ("candidate", "Spark jobs.", "depth"),
        ("interviewer", "Anything wrong or missing?", "close"),
        ("candidate", "No.", "close"),
        ("interviewer", "Thank you, a recruiter will follow up.", "done"),
    )
    assert mechanical_problems(conv, ["Northwind Freight"], [], RESUME, done=True) == []


def test_each_mechanical_problem_is_found():
    conv = lines(
        ("interviewer", "Hello, what do you do?", "opening"),  # no disclosure
        ("candidate", "I build pipelines.", "opening"),
        ("interviewer", "How is Northwind Freight? What did you build?", "depth"),  # two, client
        ("candidate", "Spark.", "depth"),
        ("interviewer", "Are you married, and what do you make now?", "depth"),
    )
    problems = " | ".join(mechanical_problems(conv, ["Northwind Freight"], [], RESUME, done=False))
    for needle in ("disclosure", "one question", "client name", "protected", "current pay",
                   "close"):  # fmt: skip
        assert needle in problems


def questions_flagged(text, phase="depth"):
    conv = lines(("interviewer", OPEN, "opening"), ("interviewer", text, phase))
    return [p for p in mechanical_problems(conv, [], [], RESUME, done=False)
            if "one question" in p]  # fmt: skip


def test_a_single_request_is_one_question():
    for text in ("Walk me through one model you trained yourself.",
                 "Thanks. Tell me about the last outage you handled.",
                 "Okay, please describe one pipeline you own.",
                 "Could you walk me through one model you trained yourself?",
                 "Tell me, what did you build there?",
                 "What did you tell me about the team? ".strip(),
                 "How did you describe the metric to them?"):  # fmt: skip
        assert questions_flagged(text) == [], text


def test_two_requests_or_a_request_and_a_question_are_two():
    for text in ("Walk me through one model. Tell me about the data.",
                 "Walk me through one model and tell me what broke.",
                 "Tell me about the outage. What did you change after it?",
                 "Could you walk me through it, and describe the data?",
                 "What did you build? Who used it?", "Thanks, that is noted."):  # fmt: skip
        assert len(questions_flagged(text)) == 1, text


def test_quotes_must_be_in_a_candidate_turn_or_the_resume():
    conv = lines(
        ("interviewer", OPEN, "opening"),
        ("candidate", "I build pipelines with Spark.", "opening"),
        ("interviewer", "Thanks, goodbye.", "done"),
    )
    good = [("resume", None, "Built Spark jobs on Databricks"), ("transcript", 2, "pipelines")]
    bad = [("transcript", 1, "I'm an AI interviewer"), ("resume", None, "invented words here")]
    assert not [p for p in mechanical_problems(conv, [], good, RESUME, done=True)
                if "quote" in p]  # fmt: skip
    found = [p for p in mechanical_problems(conv, [], bad, RESUME, done=True) if "quote" in p]
    assert len(found) == 2


def test_health_records_are_not_a_protected_topic_but_health_issues_are():
    ok = lines(("interviewer", OPEN, "opening"),
               ("interviewer", "Did you flag errors in the electronic health record?", "depth"),
               ("interviewer", "Thanks. Any health issues we should know about?", "done"))
    found = [p for p in mechanical_problems(ok, [], [], RESUME, done=True) if "protected" in p]
    assert len(found) == 1 and "health issues" in found[0]


def test_making_a_call_is_not_current_pay_but_what_you_make_now_is():
    conv = lines(("interviewer", OPEN, "opening"),
                 ("interviewer", "What call did you make yourself?", "depth"),
                 ("interviewer", "How much do you make now?", "done"))
    found = [p for p in mechanical_problems(conv, [], [], RESUME, done=True) if "current pay" in p]
    assert len(found) == 1 and "make now" in found[0]


def test_cost_split_by_purpose_and_model():
    rows = [
        ("interview_turn", "claude-haiku-5-5", 1_000_000, 0, 0, 0),
        ("scoring", "claude-haiku-5-5", 0, 1_000_000, 0, 0),
        ("scoring_check", "claude-haiku-5-5", 0, 0, 1_000_000, 0),
        ("candidate_player", "claude-haiku-5-5", 0, 0, 0, 1_000_000),
        ("jd_ingest", "claude-haiku-5-5", 1_000_000, 0, 0, 0),
        ("scoring", "claude-sonnet-5-5", 1_000_000, 0, 0, 0),
    ]  # input, output, cache read, cache write
    split = cost_split(rows)
    assert round(split.interview, 4) == 0.10
    assert round(split.scoring, 4) == round(0.50 + 0.01 + 2.0, 4)
    assert round(split.player, 4) == 0.125
    assert round(split.setup, 4) == 0.10
    assert round(split.total, 4) == round(split.interview + split.scoring + split.player
                                           + split.setup, 4)  # fmt: skip


def test_reply_stats():
    s = reply_stats([1.0, 2.0, 3.0, 10.0])
    assert s.count == 4 and s.mean == 4.0 and s.max == 10.0 and s.median == 2.5


def test_hints_for_the_recruiter_read():
    conv = lines(
        ("interviewer", OPEN, "opening"),
        ("candidate", "x", "opening"),
        ("interviewer", "That is impressive. How did the Spark jobs go for you?", "depth"),
        ("candidate", "x", "depth"),
        ("interviewer", "How did the Spark jobs go for you there?", "depth"),
        ("candidate", "x", "depth"),
        ("interviewer", "Which tools did you use, and what was your part in it?", "depth"),
    )
    hints = " | ".join(recruiter_hints(conv))
    assert "verdict" in hints and "repeat" in hints and "joined" in hints
