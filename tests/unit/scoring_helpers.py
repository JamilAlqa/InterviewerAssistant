"""Builders for the scoring tests: an interview in the database, and a model answering per role."""

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.candidates.schemas import CandidateProfile, Job
from app.db.models import (
    Candidate,
    Interview,
    Recruiter,
    Resume,
    Role,
    RoleRequirement,
    TrendPoint,
)
from app.db.models import Turn as TurnRow
from app.interview.state import InterviewState
from app.llm.client import FakeScriptError
from app.matching.claims import Reading, Readings
from app.matching.quotes import verify_quote
from app.matching.scoring import Judgment, RoleScoring
from app.roles.schemas import Requirement, RoleCard
from tests.unit.answer_helpers import said

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
RESUME = (
    "Dana Whitfield\n"
    "Senior Data Engineer, Larkspur Health (2021-03 to present)\n"
    "Built Kafka pipelines that move four billion rows a month.\n"
    "Owned the dbt project and the claims marts.\n"
    "Wrote the data quality checks that run on every load and page the on-call engineer.\n"
    "Education: BSc Computer Science. Skills: Python, SQL, Kafka, Spark, dbt.\n"
)
PAY_Q = "What pay are you hoping for in your next role?"
AUTH_Q = "Are you authorized to work in the US, and would you need sponsorship?"
TURNS = [
    (1, "interviewer", "Tell me about your current role."),
    (2, "candidate", "I run the Spark jobs and the schema checks myself, and I set up the dbt "
     "project."),
    (3, "interviewer", "Have you used Terraform, or managed any team?"),
    (4, "candidate", "No, I have never used Terraform. I mentor two juniors."),
    (5, "interviewer", AUTH_Q),
    (6, "candidate", "Yes, I'm authorized, and no, I wouldn't need sponsorship."),
    (7, "interviewer", PAY_Q),
    (8, "candidate", "I make one seventy now, and I'm hoping for around one ninety five."),
]  # fmt: skip


def profile(**kw) -> CandidateProfile:
    base = dict(
        name="Dana Whitfield", email="dana@example.com", location="Denver, CO", headline=None,
        jobs=[Job(title="Senior Data Engineer", company="Larkspur Health", start="2021-03",
                  end=None, summary="Kafka pipelines and the dbt project.")],
        skills=["Python", "Spark"], education=[],
    )  # fmt: skip
    return CandidateProfile(**(base | kw))


LABELS: dict[str, str] = {}  # requirement id -> label, so that RoleLLM can agree with a script


@dataclass
class RoleSpec:
    title: str
    musts: list = field(default_factory=lambda: ["Pipelines", "Modeling", "Quality"])
    nices: list = field(default_factory=lambda: ["Terraform"])
    pay: tuple[int | None, int | None] = (170000, 210000)
    location: str = "United States"
    work_model: str = "remote"
    client_name: str | None = None
    is_public: bool = False
    status: str = "open"
    keywords: list[str] = field(default_factory=lambda: ["engineer"])


@dataclass
class Made:
    owner_id: uuid.UUID
    candidate_id: uuid.UUID
    interview_id: uuid.UUID
    roles: dict[str, uuid.UUID]
    reqs: dict[str, dict[str, uuid.UUID]]  # title -> label -> requirement id


def _parts(item) -> tuple[str, str, list[str]]:
    """A label, or (label, description, recognize_by) for a requirement written out in full."""
    if isinstance(item, str):
        return item, f"{item} work.", [item.lower()]
    return item


def _req(item) -> Requirement:
    label, description, keywords = _parts(item)
    return Requirement(label=label, description=description, recognize_by=keywords)


async def make_world(
    db,
    specs: list[RoleSpec] | None = None,
    *,
    turns=TURNS,
    resume: str | None = RESUME,
    resume_row: bool = True,
    resume_created_at: datetime | None = None,
    scoring_started_at: datetime | None = None,
    work_flag: tuple[bool, str] | None = None,
    candidate_profile: CandidateProfile | None = None,
    facts: dict[str, str] | None = None,
    status: str = "completed",
    scoring_status: str = "pending",
    state_extra: dict | None = None,
    trend: dict[str, float] | None = None,
    email: str = "owner@x.test",
) -> Made:
    specs = specs if specs is not None else [RoleSpec("Alpha")]
    owner = Recruiter(email=email, password_hash="x")
    db.add(owner)
    await db.flush()
    prof = candidate_profile or profile()
    cand = Candidate(owner_id=owner.id, name=prof.name, email=prof.email, profile=prof.model_dump())
    db.add(cand)
    await db.flush()
    if work_flag:
        cand.work_authorized, cand.work_auth_evidence = work_flag
    if resume_row:
        row = Resume(candidate_id=cand.id, s3_key="k", filename="r.pdf", extracted_text=resume)
        if resume_created_at:
            row.created_at = resume_created_at
        db.add(row)
    roles, reqs = {}, {}
    for spec in specs:
        card = RoleCard(
            title=spec.title, title_variants=[], seniority="Senior", min_years=None,
            location=spec.location, work_model=spec.work_model,
            must_haves=[_req(x) for x in spec.musts], nice_to_haves=[_req(x) for x in spec.nices],
            exclusions=[], relevant_experience_keywords=spec.keywords,
            pay_min=None, pay_max=None, public_summary=f"Work as {spec.title}.",
        )  # fmt: skip
        role = Role(
            owner_id=owner.id, title=spec.title, jd_text="jd", card=card.model_dump(),
            status=spec.status, client_name=spec.client_name, is_public=spec.is_public,
            pay_min=spec.pay[0], pay_max=spec.pay[1],
        )  # fmt: skip
        db.add(role)
        await db.flush()
        roles[spec.title], reqs[spec.title] = role.id, {}
        for kind, labels in (("must", spec.musts), ("nice", spec.nices)):
            for item in labels:
                label, description, keywords = _parts(item)
                r = RoleRequirement(role_id=role.id, kind=kind, label=label,
                                    description=description, keywords=keywords)  # fmt: skip
                db.add(r)
                await db.flush()
                reqs[spec.title][label] = r.id
                LABELS[str(r.id)] = label
    state = InterviewState(
        started_at=NOW, last_active_at=NOW, roles_in_play=list(roles.values())[:1],
        role_ids=list(roles.values()), facts=facts or {}, **(state_extra or {}),
    )  # fmt: skip
    interview = Interview(
        candidate_id=cand.id, status=status, scoring_status=scoring_status,
        scoring_started_at=scoring_started_at, state=state.model_dump(mode="json"),
    )  # fmt: skip
    db.add(interview)
    await db.flush()
    for n, speaker, text in turns:
        db.add(TurnRow(interview_id=interview.id, n=n, speaker=speaker, text=text, phase="opening",
                       started_at=NOW, ended_at=NOW))  # fmt: skip
    for title, score in (trend or {}).items():
        db.add(TrendPoint(interview_id=interview.id, role_id=roles[title], turn_n=8, score=score))
    await db.commit()
    return Made(owner.id, cand.id, interview.id, roles, reqs)


def judge(made: Made, title: str, label: str, verdict="met", quote="", source="none", turn=0):
    return Judgment(requirement_id=str(made.reqs[title][label]), verdict=verdict, quote=quote,
                    source=source, turn=turn)  # fmt: skip


class RoleLLM:
    """Plays the model for a whole pass.

    Per-role calls are answered from a dict keyed by the role title found in the request. The
    "answers" call returns `answers` (nothing was said, unless given). The "check" call returns
    `check(requirement, words)`; without one it agrees with every scripted verdict. An exception
    anywhere is raised. `calls` holds the per-role calls, `all_calls` every call.
    """

    def __init__(self, scripts: dict, gate=None, *, answers=None, check=None):
        self.scripts = scripts
        self.answers = answers if answers is not None else said()
        self.check = check or self._agree
        self.all_calls: list[dict] = []
        self.active = self.peak = 0
        self.finished: list[str] = []
        self.started: list[str] = []
        self.gate = gate

    @property
    def calls(self) -> list[dict]:
        return [c for c in self.all_calls if c["purpose"] == "scoring"]

    def purposes(self) -> list[str]:
        return [c["purpose"] for c in self.all_calls]

    def check_items(self) -> list[dict]:
        sent = [c["messages"][0]["content"] for c in self.all_calls
                if c["purpose"] == "scoring_check"]  # fmt: skip
        return [item for content in sent for item in json.loads(content)]

    def _agree(self, requirement: str, words: str) -> str:
        for script in self.scripts.values():
            for j in script.judgments if isinstance(script, RoleScoring) else []:
                label = LABELS.get(j.requirement_id, "?")
                if requirement.startswith(f"{label}:") and verify_quote(j.quote, words):
                    return {"met": "shows_it", "contradicted": "rules_it_out"}[j.verdict]
        return "neither"

    def _reply(self, purpose: str, messages: list[dict], title: str | None):
        if purpose == "scoring_answers":
            return self.answers
        if purpose == "scoring_check":
            if isinstance(self.check, Exception):
                return self.check
            items = json.loads(messages[0]["content"])
            return Readings(readings=[
                Reading(id=i["id"], named="it", reading=self.check(i["requirement"], i["words"]))
                for i in items
            ])  # fmt: skip
        return self.scripts[title]

    async def parse(self, *, purpose, system, messages, schema, effort="low", interview_id=None):
        title = None
        if purpose == "scoring":
            text = "\n".join(b["text"] for b in messages[0]["content"]) + "\n"
            title = next(t for t in self.scripts if f"Title: {t}\n" in text)
        self.all_calls.append(dict(purpose=purpose, system=system, messages=messages,
                                   schema=schema, effort=effort, interview_id=interview_id,
                                   title=title))  # fmt: skip
        self.started.append(f"{purpose}:{title}")
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0)
            if self.gate is not None and title is not None:
                await self.gate(title)
            out = self._reply(purpose, messages, title)
            if isinstance(out, Exception):
                raise out
            if not isinstance(out, schema):
                raise FakeScriptError(f"{purpose} {title}: wanted {schema.__name__}")
            return out
        finally:
            self.active -= 1
            self.finished.append(f"{purpose}:{title}")


def scoring(*judgments) -> RoleScoring:
    return RoleScoring(judgments=list(judgments))
