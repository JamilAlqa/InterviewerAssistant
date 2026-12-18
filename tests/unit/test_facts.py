"""Cleaning two opening facts: work authorization, and place plus setup."""

import pytest

from app.interview.facts import (
    answers_authorization,
    auth_fact,
    missing_location_part,
    own_auth_fact,
)

YES, NO = "authorized to work in the US", "not authorized to work in the US"
NEEDS, NONE = "needs sponsorship", "no sponsorship needed"


@pytest.mark.parametrize(
    ("said", "fact"),
    [
        ("needs sponsorship", NEEDS),
        ("would need TN visa sponsorship", NEEDS),
        ("needs H one B sponsorship", NEEDS),
        ("on O P T, will need sponsorship next year", NEEDS),
        ("Canadian citizen who would need a TN visa", NEEDS),
        ("would need an employer to sponsor him", NEEDS),
        ("sponsorship required", NEEDS),
        ("yes, sponsorship", NEEDS),
        ("H-1B, needs a transfer", NEEDS),
        ("no sponsorship now, but will need it in two years", NEEDS),
        # the candidate's own words, as speech to text writes them
        ("no I would need sponsorship", NEEDS),
        ("I'm not authorized and would need sponsorship", f"{NO}, {NEEDS}"),
        ("I am on an H one B so yes I'd need you to sponsor the transfer", NEEDS),
        ("Yes, I'm authorized, and no, I wouldn't need sponsorship.", f"{YES}, {NONE}"),
        ("I don't have a visa yet, you'd have to sponsor me", NEEDS),
        ("I wont need any sponsorship", NONE),
        ("I'm authorized through my O P T until June, after that I'd need sponsorship",
         f"{YES}, {NEEDS}"),
        ("not authorized to work in the US, needs sponsorship", f"{NO}, {NEEDS}"),
        ("isn't authorized yet; needs sponsorship", f"{NO}, {NEEDS}"),
        ("authorized on an H-1B, needs sponsorship to transfer", f"{YES}, {NEEDS}"),
        ("authorized to work in the US", YES),
        ("authorized, no sponsorship needed", f"{YES}, {NONE}"),
        ("authorised to work, does not need sponsorship", f"{YES}, {NONE}"),
        ("green card holder, no sponsorship needed", NONE),
        ("doesn't require any sponsorship", NONE),
        ("US citizen", ""),
        ("on an E A D", ""),
        ("Canadian", ""),
    ],
)
def test_auth_fact_is_one_of_a_few_plain_phrases(said, fact):
    assert auth_fact(said) == fact


@pytest.mark.parametrize(
    ("answer", "fact"),
    [
        ("I'm on O P T right now so I'd need it later on.", NEEDS),
        ("Yes, authorized, and I don't need it.", f"{YES}, {NONE}"),
        ("I'm on an H one B.", ""),
        ("I'm not sure I'd need sponsorship.", ""),
        ("I think I'd need sponsorship, it depends.", ""),
    ],
)
def test_own_auth_fact_reads_the_answer_next_to_its_question(answer, fact):
    assert answers_authorization(answer)  # covered either way
    assert own_auth_fact(answer) == fact


@pytest.mark.parametrize(
    ("fact", "missing"),
    [
        ("Denver, remote is best but hybrid is fine", None),
        ("Chicago; remote or hybrid", None),
        ("Based in Austin, three days in the office", None),
        ("lives near the coast, work from home", None),
        ("Remote, anywhere in the US", None),
        ("Columbus, open to anything", None),
        ("Toronto, would relocate to New York, in person", None),
        ("Denver", "setup"),
        ("Based in Raleigh, NC", "setup"),
        ("remote", "place"),
        ("Fully remote only", "place"),
        ("Prefers hybrid, three days a week", "place"),
        ("Wants remote work", "place"),
    ],
)
def test_missing_location_part(fact, missing):
    assert missing_location_part(fact) == missing
