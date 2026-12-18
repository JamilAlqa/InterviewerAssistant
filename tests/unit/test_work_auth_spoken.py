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
    assert r.authorized is True and r.reached
    assert r.evidence == "Yes, I'm authorized, and no, I wouldn't need sponsorship."
    assert r.turn_n == 2
    assert r.verify == []


YES = [
    "Yes, I'm authorized, and no, I wouldn't need sponsorship.",
    "Yes, I am authorized to work in the US and I don't need sponsorship.",
    "I'm authorized to work here without sponsorship.",
    "Yeah, authorized, no sponsorship needed.",
    "Yes, I'm legally authorized, and I will not need sponsorship, ever.",
    "I'm a US citizen, so no.",
    "I am a U.S. citizen.",
    "Yes, I'm an American citizen.",
    "I'm a permanent resident, so I'm good on both.",
    "I'm a green card holder, no sponsorship needed.",
    "I have a green card.",
    "Yes I'm authorized and I do not need sponsorship",
    "No, I don't need sponsorship.",
    "I'm a citizen.",
    "Authorized, and I would never need sponsorship.",
    "Yes. I'm a naturalized US citizen.",
]
NO = [
    "I need sponsorship.",
    "No, I'm not authorized to work in the US.",
    "I'm on an H-1B.",
    "I'm on an H1B right now.",
    "I'm currently on OPT, so yes, I will need sponsorship.",
    "Yes, I would need sponsorship.",
    "I am not legally authorized to work here.",
    "I'm on a student visa, F-1, so I'd need sponsorship.",
    "I will require sponsorship.",
    "I don't have work authorization.",
    "I'm on a TN visa.",
    "I'm authorized, but I would need sponsorship.",
    "I'm going to need sponsorship.",
]
UNKNOWN = [  # hedges, time limits, past or pending, other people, corrections, plain "yes"
    "I don't think I'll need sponsorship.",
    "I think I'm authorized.",
    "Probably not, I'd have to check.",
    "Not now, but later I'd need sponsorship.",
    "I'm authorized until my OPT runs out.",
    "I'm authorized for now.",
    "I had an H1B.",
    "My green card is pending.",
    "I applied for a green card last year.",
    "My wife is a US citizen.",
    "My wife is a citizen and I'm on an H-1B.",
    "I can't work without sponsorship.",
    "Yes, I'm authorized. Sorry, I misspoke, I would need sponsorship.",
    "I'm a citizen, actually no, scratch that.",
    "It depends on the role.",
    "I'm authorized if the company files the paperwork.",
    "Yes",
    "yeah, sure.",
    "No.",
    "I'm authorized to work in the US.",
    "I'm not sure, honestly.",
    "I was a US citizen.",
    "I'm a citizen of Canada.",
    "I'm on an H-1B, and I don't need sponsorship for the next three years.",
]


@pytest.mark.parametrize("answer", YES)
def test_clear_yes(answer):
    r = reading(answer)
    assert r.authorized is True, answer


@pytest.mark.parametrize("answer", NO)
def test_clear_no(answer):
    r = reading(answer)
    assert r.authorized is False, answer


@pytest.mark.parametrize("answer", UNKNOWN)
def test_everything_else_is_unknown_with_a_line_naming_the_answer(answer):
    r = reading(answer)
    assert r.authorized is None and r.evidence is None, answer
    assert len(r.verify) == 1 and r.verify[0].startswith("Work authorization:")
    assert "turn 2" in r.verify[0], r.verify


def test_the_line_names_the_answer_to_look_at():
    assert reading("No.").verify == [
        "Work authorization: the answer in turn 2 was unclear, "
        "confirm authorization and sponsorship"
    ]
    assert reading("Yes").verify == [
        "Work authorization: confirm whether sponsorship would be needed (answer in turn 2)"
    ]


def test_reached_tells_a_missing_answer_from_an_unclear_one():
    assert reading("No.").reached is True
    assert reading("Let's talk about the role instead.").reached is False
    r = reading("Yes", question=False)
    assert not r.reached and r.verify == ["Work authorization: not answered"]


def test_citizenship_and_visa_words_are_not_stored():
    assert reading("I'm a US citizen, so no.").evidence == "Stated in answer 2"
    assert reading("I'm on an H-1B right now.").evidence == "Stated in answer 2"
    assert reading("I'm not authorized to work in the US.").evidence == (
        "I'm not authorized to work in the US."
    )


def test_conflict_between_answers_is_unknown_with_a_line():
    r = reading("I don't need sponsorship.", "I'm on OPT and would need sponsorship.")
    assert r.authorized is None and r.reached
    assert r.verify == [
        "Work authorization: answers in turns 2 and 4 disagree, confirm on the call"
    ]


def test_a_later_correction_clears_an_earlier_clear_answer():
    r = reading("Yes, I'm authorized and I don't need sponsorship.", "Sorry, I misspoke earlier.")
    assert r.authorized is None and r.reached
    assert "turn 4" in r.verify[0] or "turns 2 and 4" in r.verify[0]


def test_sponsorship_wording_outside_the_answer_means_nothing():
    turns = [
        (1, "interviewer", "Tell me about a project you led."),
        (2, "candidate", "The project had no sponsorship from leadership, so we ran it ourselves."),
        (3, "interviewer", "Did you need budget for it?"),
        (4, "candidate", "We needed sponsorship from finance to buy licenses."),
    ]
    r = read_work_auth(turns)
    assert r.authorized is None and not r.reached
    assert r.verify == ["Work authorization: not answered"]


def test_a_first_person_statement_outside_the_answer_counts():
    turns = [
        (1, "interviewer", "Tell me about your move to Denver."),
        (2, "candidate", "I'm a US citizen, so moving was easy."),
    ]
    r = read_work_auth(turns)
    assert r.authorized is True and r.turn_n == 2


def test_interviewer_words_are_never_evidence():
    r = read_work_auth(
        [Q, (2, "interviewer", "So you are a US citizen and need no sponsorship?"),
         (3, "candidate", "Let's talk about the role.")]  # fmt: skip
    )
    assert r.authorized is None and not r.reached
    assert r.verify == ["Work authorization: not answered"]


def test_not_a_citizen_alone_says_nothing():
    r = reading("I'm not a US citizen.")
    assert r.authorized is None
