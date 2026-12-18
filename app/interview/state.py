"""Data types of the interview: saved state, the model's decision, one spoken turn."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, model_validator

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
    active_seconds: float = 0.0  # time spent talking; a break between answers hardly counts
    last_active_at: datetime
    # A covered topic has a fact below or is in one of the next two lists. A topic in none of them
    # was never answered: the recruiter should ask.
    covered_topics: list[str] = []
    declined_topics: list[str] = []  # would rather not say, does not know, or did not answer twice
    withheld_topics: list[str] = []  # answered only with protected details, which are not stored
    roles_in_play: list[UUID]  # empty once the candidate's own words rule out every role
    # As reported by the model. An answer it failed on is only in the transcript, which is the
    # record, until a later turn picks it up.
    facts: dict[str, str] = {}
    held_roles: list[UUID] = []  # ruled out during the opening, but kept to have enough to ask
    role_ids: list[UUID]  # every role the interview started with; fixes the cached role list
    narrowing_turns: int = 0
    depth_answers: int = 0  # answers to questions of the depth part
    general_answers: int = 0  # answers given since no role was left in play
    must_haves_asked: list[str] = []  # "<role id>:<index of the must-have on the card>"
    last_asked: list[str] = []  # those the last reply asked about
    ready_to_close: bool = False  # the model said so during depth
    open_question: bool = True  # the last question asked for more than a short fact
    followed_up: bool = False  # the last reply already followed up on a short answer
    failures: int = 0  # model failures in a row

    @model_validator(mode="before")
    @classmethod
    def _fill_last_active_at(cls, data: Any) -> Any:
        """States saved before active time was counted have no `last_active_at`."""
        if isinstance(data, dict) and "last_active_at" not in data and "started_at" in data:
            return data | {"last_active_at": data["started_at"]}
        return data


class Fact(BaseModel):
    key: str
    value: str


class TurnDecision(BaseModel):
    """What the model returns each turn. Facts are a list: strict schemas forbid free keys.

    `nothing_more_on` has the must-haves the candidate cannot say more about: they count as asked.
    `improper_request` and `ask_about` are not used in code. They come before `reply` so that the
    model settles both before it writes what it says.
    """

    topics_covered: list[str]
    topics_declined: list[str]
    facts: list[Fact]
    drop_roles: list[str]
    nothing_more_on: list[str]
    improper_request: bool
    ask_about: str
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
