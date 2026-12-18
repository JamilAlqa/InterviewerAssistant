import pytest

from app.matching.work_auth_spoken import read_work_auth

Q = (1, "interviewer", "Are you authorized to work in the US, and would you need sponsorship?")


def reading(*answers, question=True):
    turns = [Q] if question else []
    for i, a in enumerate(answers):
        turns.append((len(turns) + 1, "candidate", a))
        if i < len(answers) - 1:
            turns.append((len(turns) + 1, "interviewer", "Thanks. What else?"))
    return read_work_auth(turns)


def test_authorized_and_no_sponsorship_is_yes():
    r = reading("Yes, I'm authorized, and no, I wouldn't need sponsorship.")
    assert r.authorized is True
    assert r.evidence == "Yes, I'm authorized, and no, I wouldn't need sponsorship."
    assert r.turn_n == 2
    assert r.verify == []


def test_not_authorized_is_no():
    r = reading("I'm not authorized to work in the US.")
    assert r.authorized is False


def test_needs_sponsorship_is_no():
    r = reading("I'm authorized for now but I would need sponsorship later.")
    assert r.authorized is False


def test_no_alone_is_unclear():
    r = reading("No.")
    assert r.authorized is None
    assert r.verify == [
        "Work authorization: the answer was unclear, confirm authorization and sponsorship"
    ]


@pytest.mark.parametrize("text", ["Yes", "yeah, sure.", "I am"])
def test_yes_alone_is_unknown_with_a_check(text):
    r = reading(text)
    assert r.authorized is None
    assert r.verify == ["Work authorization: confirm whether sponsorship would be needed"]


def test_yes_alone_without_our_question_is_nothing():
    r = reading("Yes", question=False)
    assert r.authorized is None
    assert r.verify == ["Work authorization: not answered"]


def test_citizen_is_yes_but_the_evidence_is_not_stored():
    r = reading("I'm a US citizen, so no.")
    assert r.authorized is True
    assert r.evidence == "Stated in answer 2"


def test_visa_type_is_no_and_not_stored():
    r = reading("I'm on an H-1B right now.")
    assert r.authorized is False
    assert r.evidence == "Stated in answer 2"


def test_conflict_is_unknown_with_a_line():
    r = reading("I don't need sponsorship.", "Actually, I'm on OPT and would need sponsorship.")
    assert r.authorized is None
    assert r.verify == [
        "Work authorization: answers in turns 2 and 4 disagree, confirm on the call"
    ]


def test_interviewer_words_are_never_evidence():
    r = read_work_auth(
        [Q, (2, "interviewer", "So you are a US citizen and need no sponsorship?"),
         (3, "candidate", "Let's talk about the role.")]  # fmt: skip
    )
    assert r.authorized is None
    assert r.verify == ["Work authorization: not answered"]


def test_authorized_without_sponsorship_answer_is_unknown():
    r = reading("I'm authorized to work in the US.")
    assert r.authorized is None
    assert r.verify == ["Work authorization: confirm whether sponsorship would be needed"]


def test_not_a_citizen_alone_says_nothing():
    r = reading("I'm not a US citizen.")
    assert r.authorized is None
