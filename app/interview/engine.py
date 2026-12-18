"""The interview engine: text in, text out. Pure apart from the model and embedding calls.

Code decides the phase before each model call and tells the model which phase to speak in, so the
spoken reply always fits it. What the model reports back (topics, facts, dropped roles) is checked,
stored, and takes effect from the next turn.
"""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.candidates.schemas import CandidateProfile
from app.embeddings.base import Embedder
from app.interview.messages import (
    must_have_keys,
    render_messages,
    render_system,
    scrub_hidden,
)
from app.interview.state import (
    EMAIL,
    FACT_KEYS,
    OPENING_TOPICS,
    InterviewFinishedError,
    InterviewState,
    Line,
    Phase,
    RoleView,
    Turn,
    TurnDecision,
)
from app.interview.trend import trend_scores
from app.llm.client import LLMClient, LLMError

log = logging.getLogger(__name__)

MAX_TURNS = 30
MAX_TIME = timedelta(minutes=20)
DEPTH_ROLES = 3
MAX_NARROWING_TURNS = 8

FALLBACKS = (
    "Thanks, I've got that. What else about your recent work would be good for me to know?",
    "Got it, thank you. Is there a project you're proud of that we haven't talked about yet?",
    "Thanks for that. What would you want more of in your next role?",
)
FALLBACK_CLOSE = (
    "Thank you, that covers what I wanted to ask. A recruiter will review our whole conversation "
    "and follow up on next steps. Is there anything you'd like to correct or add before we finish?"
)
FALLBACK_GOODBYE = (
    "Thank you, I've added that to the conversation for the recruiter. It was good talking with "
    "you. Goodbye."
)
_ADDRESS = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _first_name(name: str) -> str | None:
    given = name.split(",", 1)[1] if "," in name else name
    words = [w for w in given.split() if not w.endswith(".")]  # drops "Dr." and initials
    if not words:
        return None
    return words[0].capitalize() if words[0].isupper() else words[0]


def _is_short(text: str) -> bool:
    """One or two words, and not a number, date or amount."""
    return len(text.split()) <= 2 and not any(ch.isdigit() for ch in text)


class InterviewEngine:
    """After `respond`: `state` and `history` are updated, `trend` has the latest score per role,
    and `answer_vec` is the vector of the last answer, or None if embedding failed."""

    def __init__(
        self,
        llm: LLMClient,
        embedder: Embedder,
        roles: list[RoleView],
        profile: CandidateProfile,
        state: InterviewState | None = None,
        *,
        chunk_vecs: list[list[float]] | None = None,
        history: list[Line] | None = None,
        interview_id: UUID | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if not roles:
            raise ValueError("an interview needs at least one role")
        self._llm = llm
        self._embedder = embedder
        self._roles = sorted(roles, key=lambda r: r.id)
        self._profile = profile
        self._interview_id = interview_id
        self._clock = clock
        self._chunk_vecs = list(chunk_vecs or [])
        self._must_haves = must_have_keys(self._roles)
        self.history = list(history or [])
        ids = [r.id for r in self._roles]
        self.state = state or InterviewState(started_at=clock(), roles_in_play=ids, role_ids=ids)
        self.trend = self._trend(self._chunk_vecs)
        self.answer_vec: list[float] | None = None

    async def opening(self) -> Turn:
        """The fixed first line. No model call, so the AI disclosure is always said in full."""
        name = _first_name(self._profile.name)
        text = (
            f"Hi {name or 'there'}, thanks for joining. I'm an AI interviewer, and this will take "
            "about 15 to 20 minutes. A recruiter reviews everything afterwards. To start, what's "
            "your current role, and what are you working on these days?"
        )
        self.history.append(Line(speaker="interviewer", text=text))
        return Turn(text=text, phase=self.state.phase, done=False)

    async def respond(self, candidate_text: str) -> Turn:
        """Take one answer and return the next thing to say. Provider failures never escape."""
        if self.state.phase == "done":
            raise InterviewFinishedError("this interview is already finished")
        await self._embed(candidate_text)

        self.state = self.state.model_copy(update={"turn_count": self.state.turn_count + 1})
        next_state = self.state.model_copy(deep=True)
        next_state.phase = self._next_phase()
        if next_state.phase == "depth" and len(next_state.roles_in_play) > DEPTH_ROLES:
            next_state.roles_in_play = self._closest(next_state.roles_in_play)[:DEPTH_ROLES]
        short_note = self._short_note(candidate_text, next_state.phase)

        try:
            decision = await self._ask(candidate_text, next_state, short_note)
            text = self._spoken(decision.reply)
            if not text:
                raise LLMError("the reply was blank")
        except LLMError as err:
            log.warning("interview turn fell back: %s", err)
            text = self._fall_back(next_state.phase)
        else:
            next_state.followed_up = short_note == "follow_up"
            if next_state.phase == "narrowing":
                next_state.narrowing_turns += 1
            self._apply(decision, next_state)
            self.state = next_state

        self.history += [
            Line(speaker="candidate", text=candidate_text),
            Line(speaker="interviewer", text=text),
        ]
        return Turn(text=text, phase=self.state.phase, done=self.state.phase == "done")

    # --- trend ---

    def _trend(self, chunk_vecs: list[list[float]]) -> dict[UUID, float]:
        return trend_scores({r.id: r.must_have_vecs for r in self._roles}, chunk_vecs)

    async def _embed(self, text: str) -> None:
        self.answer_vec = None
        try:
            (vec,) = await self._embedder.embed([text])
            self.trend = self._trend([*self._chunk_vecs, vec])
        except Exception:  # any provider's error: the trend is a hint, the interview goes on
            log.warning("could not embed an answer; keeping the last trend", exc_info=True)
            return
        self._chunk_vecs.append(vec)
        self.answer_vec = vec

    def _closest(self, role_ids: list[UUID]) -> list[UUID]:
        return sorted(role_ids, key=lambda rid: self.trend[rid], reverse=True)

    # --- decisions made in code, before the model speaks ---

    def _topics_left(self) -> list[str]:
        required = OPENING_TOPICS if self._profile.email else (*OPENING_TOPICS, EMAIL)
        return [t for t in required if t not in self.state.covered_topics]

    def _time_left(self) -> timedelta:
        return MAX_TIME - (self._clock() - self.state.started_at)

    def _all_asked(self) -> bool:
        in_play = {str(rid) for rid in self.state.roles_in_play}
        needed = {k for k in self._must_haves.values() if k.split(":")[0] in in_play}
        return needed <= set(self.state.must_haves_asked)

    def _next_phase(self) -> Phase:
        s = self.state
        if s.phase == "close":
            return "done"
        if s.turn_count >= MAX_TURNS or self._time_left() <= timedelta(0):
            return "close"
        if s.phase == "depth":
            return "close" if s.ready_to_close or self._all_asked() else "depth"
        if s.phase == "opening" and self._topics_left():
            return "opening"
        if len(s.roles_in_play) > DEPTH_ROLES and s.narrowing_turns < MAX_NARROWING_TURNS:
            return "narrowing"
        return "depth"

    def _short_note(self, text: str, phase: Phase) -> str | None:
        if phase in ("close", "done") or not _is_short(text):
            return None
        if self.state.followed_up:
            return "move_on"
        return "follow_up" if self.state.open_question else None

    # --- the model call and what comes back ---

    async def _ask(self, text: str, state: InterviewState, short_note: str | None) -> TurnDecision:
        return await self._llm.parse(
            purpose="interview_turn",
            system=render_system(self._roles),
            messages=render_messages(
                self.history,
                text,
                self._profile,
                state,
                self._roles,
                trend=self.trend,
                topics_left=self._topics_left(),
                short_note=short_note,
                turns_left=max(0, MAX_TURNS - state.turn_count),
                minutes_left=max(0, round(self._time_left().total_seconds() / 60)),
            ),
            schema=TurnDecision,
            effort="low",
            interview_id=self._interview_id,
        )

    def _spoken(self, reply: str) -> str:
        return scrub_hidden(" ".join(reply.split()), self._roles)

    def _fall_back(self, phase: Phase) -> str:
        """A neutral line. The state stays as it was, but a close or an end still happens."""
        if phase in ("close", "done"):
            self.state = self.state.model_copy(update={"phase": phase})
            return FALLBACK_CLOSE if phase == "close" else FALLBACK_GOODBYE
        last = next((x.text for x in reversed(self.history) if x.speaker == "interviewer"), None)
        n = FALLBACKS.index(last) + 1 if last in FALLBACKS else 0
        return FALLBACKS[n % len(FALLBACKS)]

    def _apply(self, d: TurnDecision, state: InterviewState) -> None:
        """Merge the model's report into the state, ignoring anything it made up."""
        topics = {t for t in d.topics_covered if t in FACT_KEYS}
        for fact in d.facts:
            key, value = fact.key, fact.value.strip()
            if key == EMAIL:
                value = value.rstrip(".,;")
                if not _ADDRESS.fullmatch(value):
                    topics.discard(EMAIL)
                    continue
            if key in FACT_KEYS and value:
                state.facts[key] = value
        new = [t for t in FACT_KEYS if t in topics and t not in state.covered_topics]
        state.covered_topics += new

        asked = [self._must_haves[m] for m in d.must_haves_asked if m in self._must_haves]
        state.must_haves_asked = list(dict.fromkeys([*state.must_haves_asked, *asked]))

        kept = [rid for rid in state.roles_in_play if str(rid) not in d.drop_roles]
        state.roles_in_play = kept or self._closest(state.roles_in_play)[:1]
        state.ready_to_close = state.phase == "depth" and d.ready_to_close
        state.open_question = d.open_question
