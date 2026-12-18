"""Data types of the interview: saved state, the model's decision, one spoken turn."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.roles.schemas import RoleCard

Phase = Literal["opening", "narrowing", "depth", "close", "done"]
OPENING_TOPICS = (
    "current_role",
    "looking_for",
    "pay_expectation",
    "location_work_model",
    "availability",
    "work_authorization",
)
EMAIL = "email"  # an extra opening topic when the profile has none
FACT_KEYS = (*OPENING_TOPICS, EMAIL)


class InterviewFinishedError(ValueError):
    """The interview is over; no more answers are taken."""


class InterviewState(BaseModel):
    """Everything the engine must remember between turns. Saved as JSON on the interview row."""

    phase: Phase = "opening"  # the phase of the last spoken reply
    turn_count: int = 0  # candidate turns
    started_at: datetime
    covered_topics: list[str] = []
    roles_in_play: list[UUID]
    facts: dict[str, str] = {}
    role_ids: list[UUID]  # every role the interview started with; fixes the cached role list
    narrowing_turns: int = 0
    must_haves_asked: list[str] = []  # "<role id>:<index of the must-have on the card>"
    ready_to_close: bool = False  # the model said so during depth
    open_question: bool = True  # the last question asked for more than a short fact
    followed_up: bool = False  # the last reply already followed up on a short answer


class Fact(BaseModel):
    key: str
    value: str


class TurnDecision(BaseModel):
    """What the model returns each turn. Facts are a list: strict schemas forbid free keys."""

    topics_covered: list[str]
    facts: list[Fact]
    drop_roles: list[str]
    reply: str
    open_question: bool
    must_haves_asked: list[str]
    ready_to_close: bool


class Turn(BaseModel):
    text: str
    phase: Phase
    done: bool


class Line(BaseModel):
    """One line of the conversation so far."""

    speaker: Literal["interviewer", "candidate"]
    text: str


@dataclass(frozen=True)
class RoleView:
    """What the engine needs to know about one role."""

    id: UUID
    card: RoleCard
    client_name: str | None
    is_public: bool
    must_have_vecs: list[list[float]]
