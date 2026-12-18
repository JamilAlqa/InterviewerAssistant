"""Shared builders for the interview tests: invented roles, profiles and scripted decisions."""

import uuid
from datetime import UTC, datetime, timedelta

from app.candidates.schemas import CandidateProfile
from app.interview.state import Fact, TurnDecision
from app.roles.schemas import Requirement, RoleCard

START = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now

    def forward(self, **kw):
        self.now += timedelta(**kw)


def card(title="Data Engineer", musts=3, **kw) -> RoleCard:
    base = dict(
        title=title,
        title_variants=[],
        seniority="Senior",
        min_years=None,
        location="United States",
        work_model="remote",
        must_haves=[
            Requirement(label=f"{title} skill {i}", description="In work.", recognize_by=["x"])
            for i in range(musts)
        ],
        nice_to_haves=[],
        exclusions=[],
        relevant_experience_keywords=[],
        pay_min=150000,
        pay_max=190000,
        public_summary=f"Work as a {title}.",
    )
    return RoleCard(**(base | kw))


def profile(**kw) -> CandidateProfile:
    base = dict(
        name="Dana Whitfield", email="dana@example.com", location="Denver, CO", headline=None,
        jobs=[], skills=["Python"], education=[],
    )  # fmt: skip
    return CandidateProfile(**(base | kw))


def unit(i: int, dim: int = 1024) -> list[float]:
    """A vector along one axis."""
    return [1.0 if k == i else 0.0 for k in range(dim)]


def decision(reply="Thanks. What did you build there?", **kw) -> TurnDecision:
    facts = [Fact(key=k, value=v) for k, v in kw.pop("facts", {}).items()]
    base = dict(
        topics_covered=[], topics_declined=[], drop_roles=[], improper_request=False,
        ask_about="", open_question=True, must_haves_asked=[], ready_to_close=False,
    )  # fmt: skip
    return TurnDecision(reply=reply, facts=facts, **(base | kw))


def covers(*topics: str) -> dict:
    """Decision arguments for topics that were answered: each needs a fact to count."""
    return dict(topics_covered=list(topics), facts={t: f"said {t}" for t in topics})


def role_ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i + 1) for i in range(n)]
