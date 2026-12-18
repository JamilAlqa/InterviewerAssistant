"""Builders for what the model returns from the "answers" call."""

from app.matching.answers import (
    Answers,
    AuthorizedAnswer,
    PayAnswer,
    PlaceAnswer,
    RelocationAnswer,
    SponsorshipAnswer,
    WorkModelAnswer,
)

AUTH = "Yes, I'm authorized, and no, I wouldn't need sponsorship"
PAY = "I'm hoping for around one ninety five"


def said(
    *, authorized=("", 0, "not_asked_or_answered"), sponsorship=("", 0, "unclear"),
    pay=("", 0, None, None, "unclear"), place=("", 0, "", "", ""),
    relocation=("", 0, "not_said", []), work=("", 0, "not_said", "not_said", "not_said"),
) -> Answers:  # fmt: skip
    """Each argument is (quote, turn, then the choices). The defaults say nothing was answered."""
    q = ("quote", "turn")
    return Answers(
        authorized=AuthorizedAnswer(**dict(zip((*q, "answer"), authorized, strict=True))),
        needs_sponsorship=SponsorshipAnswer(**dict(zip((*q, "answer"), sponsorship, strict=True))),
        pay=PayAnswer(**dict(zip((*q, "low", "high", "basis"), pay, strict=True))),
        place=PlaceAnswer(**dict(zip((*q, "city", "state", "country"), place, strict=True))),
        relocation=RelocationAnswer(**dict(zip((*q, "answer", "places"), relocation, strict=True))),
        work_model=WorkModelAnswer(
            **dict(zip((*q, "onsite", "hybrid", "remote"), work, strict=True))
        ),
    )


def turns_answers(**kw) -> Answers:
    """The right reading of scoring_helpers.TURNS: authorized, no sponsorship, hopes for 195."""
    return said(**(dict(
        authorized=(AUTH, 6, "yes"), sponsorship=(AUTH, 6, "no"),
        pay=(PAY, 8, 195000, 195000, "base_or_unspecified"),
    ) | kw))  # fmt: skip
