"""Shared builders for the interview tests: invented roles, profiles and scripted decisions."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from app.candidates.schemas import CandidateProfile
from app.interview.state import DropRole, Fact, TurnDecision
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


PLAIN = "Thanks. What did you build there?"


def vary(script: list) -> list:
    """The script with a different question in each plain decision: the engine has the model write
    a question again that was asked before."""
    out = []
    for n, d in enumerate(script):
        if isinstance(d, TurnDecision) and d.reply == PLAIN:
            subject = hashlib.sha256(str(n).encode()).hexdigest()[:24]
            d = d.model_copy(update={"reply": f"Thanks. What about {subject}?"})
        out.append(d)
    return out


def decision(reply=PLAIN, **kw) -> TurnDecision:
    facts = [Fact(key=k, value=v) for k, v in kw.pop("facts", {}).items()]
    base = dict(
        topics_covered=[], topics_declined=[], drop_roles=[], improper_request=False,
        nothing_more_on=[], ask_about="", open_question=True, must_haves_asked=[],
        ready_to_close=False, answered=[], restore_roles=[],
        work_authorization="not_asked", answers_last_question=True,
    )  # fmt: skip
    return TurnDecision(reply=reply, facts=facts, **(base | kw))


def asked_all(role: int = 0, musts: int = 3) -> list[str]:
    """State keys of every must-have of one role, as asked about already."""
    return [f"{role_ids(role + 1)[role]}:{i}" for i in range(musts)]


def drops(role_ids, words, denies="setup") -> list[DropRole]:
    """The roles dropped for the same words of the candidate. `denies` is place, setup, or
    "main" for the main must-have of each role (three per role in `views`)."""
    return [
        DropRole(role=str(r), words=words,
                 denies=f"M{3 * (int(str(r)[-2:], 16) - 1) + 1}" if denies == "main" else denies)
        for r in role_ids
    ]  # fmt: skip


def covers(*topics: str) -> dict:
    """Decision arguments for topics that were answered: each needs a fact to count, and work
    authorization needs to have been asked."""
    said = {"location_work_model": "Denver, hybrid"}
    told = {t: said.get(t, f"said {t}") for t in topics if t != "work_authorization"}
    out = dict(topics_covered=list(topics), facts=told)
    if "work_authorization" in topics:
        out["work_authorization"] = "answered"
    return out


def role_ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i + 1) for i in range(n)]
