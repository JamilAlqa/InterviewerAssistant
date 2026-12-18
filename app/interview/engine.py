"""The interview engine: text in, text out. Pure apart from the model and embedding calls.

Code decides the phase before each model call and tells the model which phase to speak in, so the
spoken reply always fits it. What the model reports back (topics, facts, dropped roles) is checked,
stored, and takes effect from the next turn.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from app.candidates.schemas import CandidateProfile
from app.embeddings.base import Embedder
from app.interview.messages import (
    must_have_keys,
    render_messages,
    render_system,
)
from app.interview.protected import remove_protected
from app.interview.spoken import (
    CLOSE_QUESTION,
    FALLBACK_CLOSE,
    FALLBACK_GOODBYE,
    FALLBACKS,
    NEUTRAL_QUESTIONS,
    drop_hidden,
    first_name,
    next_neutral,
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
MAX_ACTIVE_S = 20 * 60
MAX_EXCHANGE_S = 3 * 60  # the most one exchange adds to the active time
MAX_FAILURES = 3
EMBED_TIMEOUT_S = 5.0
DEPTH_ROLES = 3
MAX_OPENING_TURNS = 12
MAX_NARROWING_TURNS = 8

_ADDRESS = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}")


def _utc_now() -> datetime:
    return datetime.now(UTC)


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
        if state is None:
            now = clock()
            state = InterviewState(
                started_at=now, last_active_at=now, roles_in_play=ids, role_ids=ids
            )
        self.state = state
        self.trend = self._trend(self._chunk_vecs)
        self.answer_vec: list[float] | None = None

    async def opening(self) -> Turn:
        """The fixed first line. No model call, so the AI disclosure is always said in full."""
        name = first_name(self._profile.name)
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

        self._count_turn()
        next_state = self.state.model_copy(deep=True)
        next_state.phase = self._next_phase()
        short_note = self._short_note(candidate_text, next_state.phase)

        try:
            decision = await self._ask(candidate_text, next_state, short_note)
            if not decision.reply.strip():
                raise LLMError("the reply was blank")
        except LLMError as err:
            log.warning("interview turn fell back: %s", err)
            text = self._fall_back(next_state.phase)
        else:
            text, as_written = self._spoken(decision.reply, next_state.phase)
            if not as_written:  # its question was replaced by a neutral, open one
                decision.open_question, decision.must_haves_asked = True, []
            next_state.followed_up = as_written and short_note == "follow_up"
            next_state.failures = 0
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
            (vec,) = await asyncio.wait_for(self._embedder.embed([text]), EMBED_TIMEOUT_S)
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

    def _count_turn(self) -> None:
        """Count the answer and the time since the last one. Kept even if the model then fails."""
        now = self._clock()
        gap = (now - self.state.last_active_at).total_seconds()
        self.state = self.state.model_copy(
            update={
                "turn_count": self.state.turn_count + 1,
                "active_seconds": self.state.active_seconds + min(max(gap, 0.0), MAX_EXCHANGE_S),
                "last_active_at": now,
            }
        )

    def _seconds_left(self) -> float:
        return max(0.0, MAX_ACTIVE_S - self.state.active_seconds)

    def _all_asked(self) -> bool:
        in_play = {str(rid) for rid in self.state.roles_in_play}
        needed = {k for k in self._must_haves.values() if k.split(":")[0] in in_play}
        return needed <= set(self.state.must_haves_asked)

    def _next_phase(self) -> Phase:
        s = self.state
        if s.phase == "close":
            return "done"
        if s.turn_count >= MAX_TURNS or not self._seconds_left():
            return "close"
        if s.phase == "depth":
            return "close" if s.ready_to_close or self._all_asked() else "depth"
        # Turns count from the start, so this is how many answers the opening has had.
        if s.phase == "opening" and self._topics_left() and s.turn_count < MAX_OPENING_TURNS:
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
                focus=self._closest(state.roles_in_play)[:DEPTH_ROLES],
                topics_left=self._topics_left(),
                short_note=short_note,
                turns_left=max(0, MAX_TURNS - state.turn_count),
                minutes_left=round(self._seconds_left() / 60),
            ),
            schema=TurnDecision,
            effort="low",
            interview_id=self._interview_id,
        )

    def _last_line(self) -> str | None:
        return next((x.text for x in reversed(self.history) if x.speaker == "interviewer"), None)

    def _spoken(self, reply: str, phase: Phase) -> tuple[str, bool]:
        """What is said, and whether the model's own question is still in it."""
        reply = " ".join(reply.split())
        text = drop_hidden(reply, self._roles)
        if text == reply:
            return text, True
        if phase == "done":
            return text or FALLBACK_GOODBYE, True
        if "?" in text:
            return text, True
        if phase == "close":
            return (f"{text} {CLOSE_QUESTION}" if text else FALLBACK_CLOSE), False
        question = NEUTRAL_QUESTIONS[next_neutral(self._last_line())]
        return f"{text} {question}".strip(), False

    def _fall_back(self, phase: Phase) -> str:
        """A neutral line. The state keeps what it had, but a close or an end still happens, and
        repeated failures end in a close."""
        failures = self.state.failures + 1
        update: dict = {"failures": failures, "open_question": True, "followed_up": False}
        if phase == "done":
            text = FALLBACK_GOODBYE
        elif phase == "close" or failures >= MAX_FAILURES:
            phase, text = "close", FALLBACK_CLOSE
        else:
            phase, text = self.state.phase, FALLBACKS[next_neutral(self._last_line())]
        self.state = self.state.model_copy(update=update | {"phase": phase})
        return text

    def _apply(self, d: TurnDecision, state: InterviewState) -> None:
        """Merge the model's report into the state, ignoring anything it made up."""
        for fact in d.facts:
            key, value = fact.key, fact.value.strip()
            if key == EMAIL:
                value = value.rstrip(".,;")
                if not _ADDRESS.fullmatch(value):
                    continue
            elif value:
                value = remove_protected(value)
                if not value and key in FACT_KEYS and key not in state.facts:
                    state.withheld_topics.append(key)
            if key in FACT_KEYS and value:
                state.facts[key] = value
        # A claim alone does not cover a topic: its fact must be stored or withheld, or it was
        # declined.
        withheld = set(state.withheld_topics)
        declined = {*state.declined_topics, *d.topics_declined}
        state.withheld_topics = [t for t in FACT_KEYS if t in withheld and t not in state.facts]
        state.declined_topics = [t for t in FACT_KEYS if t in declined and t not in state.facts]
        answered = {*state.facts, *state.withheld_topics}
        covered = {t for t in d.topics_covered if t in answered} | set(state.declined_topics)
        state.covered_topics += [
            t for t in FACT_KEYS if t in covered and t not in state.covered_topics
        ]

        asked = [self._must_haves[m] for m in d.must_haves_asked if m in self._must_haves]
        state.must_haves_asked = list(dict.fromkeys([*state.must_haves_asked, *asked]))

        kept = [rid for rid in state.roles_in_play if str(rid) not in d.drop_roles]
        kept = kept or self._closest(state.roles_in_play)[:1]
        # Cut after the latest answer has ruled roles out, so those do not take a place.
        if state.phase == "depth" and len(kept) > DEPTH_ROLES:
            kept = self._closest(kept)[:DEPTH_ROLES]
        state.roles_in_play = kept
        state.ready_to_close = state.phase == "depth" and d.ready_to_close
        state.open_question = d.open_question
