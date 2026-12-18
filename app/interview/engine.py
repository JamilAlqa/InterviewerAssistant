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
from app.interview.facts import (
    answers_authorization,
    asks_authorization,
    auth_fact,
    missing_location_part,
    own_auth_fact,
)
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
    asked_before,
    cannot_say_more,
    count_questions,
    drop_hidden,
    first_name,
    is_closing,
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

AUTH = "work_authorization"
LOCATION = "location_work_model"

MAX_TURNS = 30
MAX_ACTIVE_S = 20 * 60
MAX_EXCHANGE_S = 3 * 60  # the most one exchange adds to the active time
MAX_FAILURES = 3
EMBED_TIMEOUT_S = 5.0
DEPTH_ROLES = 3
MAX_OPENING_TURNS = 12
MAX_NARROWING_TURNS = 8
MIN_DEPTH_ANSWERS = 4  # before that the model's word alone does not end the depth part
MAX_DEPTH_ANSWERS = 10
GENERAL_ANSWERS = 3  # about the person, once no role is left; then the close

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
            "your current role?"
        )
        self.history.append(Line(speaker="interviewer", text=text))
        return Turn(text=text, phase=self.state.phase, done=False)

    async def respond(self, candidate_text: str) -> Turn:
        """Take one answer and return the next thing to say. Provider failures never escape."""
        if self.state.phase == "done":
            raise InterviewFinishedError("this interview is already finished")
        await self._embed(candidate_text)

        self._count_turn()
        own_auth = self._read_authorization(candidate_text)
        next_state = self.state.model_copy(deep=True)
        next_state.phase = self._next_phase()
        short_note = self._short_note(candidate_text, next_state.phase)

        try:
            decision = await self._ask(candidate_text, next_state, short_note)
            if not decision.reply.strip():
                raise LLMError("the reply was blank")
            if fault := self._fault(decision, next_state.phase, short_note):
                decision = await self._ask_again(
                    decision, fault, candidate_text, next_state, short_note
                )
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
            self._apply(decision, next_state, own_auth)
            if is_closing(text) and self._may_close(next_state):
                next_state.phase = "close"  # the model got there first: do not close twice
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
        s = self.state
        now = self._clock()
        gap = (now - self.state.last_active_at).total_seconds()
        self.state = self.state.model_copy(
            update={
                "turn_count": self.state.turn_count + 1,
                "active_seconds": self.state.active_seconds + min(max(gap, 0.0), MAX_EXCHANGE_S),
                "last_active_at": now,
                "depth_answers": s.depth_answers + (s.phase == "depth"),
                "general_answers": s.general_answers + (not s.roles_in_play),
            }
        )

    def _read_authorization(self, answer: str) -> str:
        """Cover work authorization as soon as it is answered, and return what was said, if clear.

        The model may not write down citizenship, and at times it left out the whole fact and then
        asked again. So code reads this one answer itself.
        """
        if not asks_authorization(self._last_line()) or not answers_authorization(answer):
            return ""
        state = self.state.model_copy(deep=True)
        said = own_auth_fact(answer)
        if said:
            state.facts[AUTH] = said
        elif AUTH not in state.facts and AUTH not in state.withheld_topics:
            state.withheld_topics.append(AUTH)
        self._cover(state, [])
        self.state = state
        return said

    def _seconds_left(self) -> float:
        return max(0.0, MAX_ACTIVE_S - self.state.active_seconds)

    def _all_asked(self, s: InterviewState) -> bool:
        in_play = {str(rid) for rid in s.roles_in_play}
        needed = {k for k in self._must_haves.values() if k.split(":")[0] in in_play}
        return needed <= set(s.must_haves_asked)

    def _may_close(self, s: InterviewState) -> bool:
        """Whether depth may end when the model thinks so."""
        enough = s.depth_answers >= MIN_DEPTH_ANSWERS or self._all_asked(s)
        return s.phase == "depth" and enough

    def _next_phase(self) -> Phase:
        s = self.state
        if s.phase == "close":
            return "done"
        if s.turn_count >= MAX_TURNS or not self._seconds_left():
            return "close"
        if not s.roles_in_play:
            return "close" if s.general_answers >= GENERAL_ANSWERS else "depth"
        if s.phase == "depth":
            over = s.depth_answers >= MAX_DEPTH_ANSWERS or self._all_asked(s)
            return "close" if over or (s.ready_to_close and self._may_close(s)) else "depth"
        # Turns count from the start, so this is how many answers the opening has had.
        if s.phase == "opening" and self._topics_left() and s.turn_count < MAX_OPENING_TURNS:
            return "opening"
        if len(s.roles_in_play) > DEPTH_ROLES and s.narrowing_turns < MAX_NARROWING_TURNS:
            return "narrowing"
        return "depth"

    def _short_note(self, text: str, phase: Phase) -> str | None:
        if phase in ("close", "done"):
            return None
        if self.state.phase in ("narrowing", "depth") and cannot_say_more(text):
            return "leave_it"
        if not _is_short(text):
            return None
        if self.state.followed_up:
            return "move_on"
        return "follow_up" if self.state.open_question else None

    # --- the model call and what comes back ---

    def _fault(self, d: TurnDecision, phase: Phase, short_note: str | None) -> str | None:
        """What is wrong with the question in the reply, in words for the model."""
        asks = count_questions(d.reply)
        if phase == "done":
            return "This is the goodbye, and it asks a question. Ask nothing." if asks else None
        if asks > 1:
            return f"It asks for {asks} things. Keep the one that matters most and drop the rest."
        earlier = [x.text for x in self.history if x.speaker == "interviewer"]
        if phase != "close" and (old := asked_before(d.reply, earlier)):
            return (
                f'You already asked "{old}". If the candidate answered it, send the missing fact '
                "now and ask about something else. If they did not, ask in other words or move on."
            )
        last = [m for m in d.must_haves_asked if self._must_haves.get(m) in self.state.last_asked]
        if short_note == "leave_it" and last:
            return (
                f"The candidate has just said that they cannot say more about {', '.join(last)}. "
                "Ask about a different must-have."
            )
        return None

    async def _ask_again(self, first: TurnDecision, fault: str, *args) -> TurnDecision:
        """One second try. If it fails, the first reply is still better than a neutral line."""
        correction = f'Your draft of this reply was: "{first.reply}"\n{fault} Write it again.'
        try:
            second = await self._ask(*args, correction=correction)
        except LLMError as err:
            log.warning("the second try of a reply failed: %s", err)
            return first
        return second if second.reply.strip() else first

    async def _ask(
        self, text: str, state: InterviewState, short_note: str | None, correction: str = ""
    ) -> TurnDecision:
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
                correction=correction,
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
        if count_questions(text):
            return text, True
        if phase == "close":
            return (f"{text} {CLOSE_QUESTION}" if text else FALLBACK_CLOSE), False
        question = NEUTRAL_QUESTIONS[next_neutral(self._last_line())]
        return f"{text} {question}".strip(), False

    def _fall_back(self, phase: Phase) -> str:
        """A neutral line. The state keeps what it had, but a close or an end still happens, and
        repeated failures end in a close."""
        failures = self.state.failures + 1
        update: dict = {"failures": failures, "open_question": True, "followed_up": False,
                        "last_asked": []}  # fmt: skip
        if phase == "done":
            text = FALLBACK_GOODBYE
        elif phase == "close" or failures >= MAX_FAILURES:
            phase, text = "close", FALLBACK_CLOSE
        else:
            phase, text = self.state.phase, FALLBACKS[next_neutral(self._last_line())]
        self.state = self.state.model_copy(update=update | {"phase": phase})
        return text

    @staticmethod
    def _cover(state: InterviewState, claimed: list[str]) -> None:
        """Topics count as covered when their fact is complete or was withheld, and the model said
        so, or when they were declined. Work authorization needs no word from the model: asking
        for it again after an answer is the one thing that must not happen."""
        facts = state.facts
        complete = {k for k in facts if k != LOCATION or not missing_location_part(facts[k])}
        state.withheld_topics = [
            t for t in FACT_KEYS if t in state.withheld_topics and t not in facts
        ]
        state.declined_topics = [
            t for t in FACT_KEYS if t in state.declined_topics and t not in complete
        ]
        answered = {*complete, *state.withheld_topics}
        covered = (answered & {*claimed, AUTH}) | set(state.declined_topics)
        state.covered_topics += [
            t for t in FACT_KEYS if t in covered and t not in state.covered_topics
        ]

    def _apply(self, d: TurnDecision, state: InterviewState, own_auth: str = "") -> None:
        """Merge the model's report into the state, ignoring anything it made up. `own_auth` is
        what code read in an answer on work authorization just now."""
        for fact in d.facts:
            key, value = fact.key, fact.value.strip()
            if key == EMAIL:
                value = value.rstrip(".,;")
                if not _ADDRESS.fullmatch(value):
                    continue
            elif value:
                value = auth_fact(value) if key == AUTH else remove_protected(value)
                if not value and key in FACT_KEYS and key not in state.facts:
                    state.withheld_topics.append(key)
            if key == AUTH and "sponsorship" in own_auth:
                continue  # the candidate's own words, read by code, stand
            if key == LOCATION and value:
                value = self._whole_location(state.facts.get(key, ""), value)
            if key in FACT_KEYS and value:
                state.facts[key] = value
        state.declined_topics += d.topics_declined
        self._cover(state, d.topics_covered)

        def keys(labels: list[str]) -> list[str]:
            return [self._must_haves[m] for m in labels if m in self._must_haves]

        state.last_asked = keys(d.must_haves_asked)
        asked = [*state.must_haves_asked, *keys(d.nothing_more_on), *state.last_asked]
        state.must_haves_asked = list(dict.fromkeys(asked))

        before = state.roles_in_play
        state.roles_in_play = self._still_in_play(state, d.drop_roles)
        if state.phase == "opening":
            named = {str(r) for r in state.held_roles} | set(d.drop_roles)
            state.held_roles = [r for r in state.roles_in_play if str(r) in named]
        elif before:  # the model has been reminded of them and has decided
            state.held_roles = []
        state.ready_to_close = state.phase == "depth" and d.ready_to_close
        state.open_question = d.open_question

    @staticmethod
    def _whole_location(old: str, new: str) -> str:
        """The new fact, joined to the old one when it lacks a half that the old one has."""
        missing = missing_location_part(new)
        if old and missing and missing_location_part(old) != missing:
            return f"{old}; {new}"
        return new

    def _still_in_play(self, state: InterviewState, drop: list[str]) -> list[UUID]:
        """The roles left after the drops. `state.phase` is the part this reply belongs to."""
        in_play = state.roles_in_play
        if state.phase in ("close", "done"):  # nothing more is asked about a role
            return in_play
        kept = [rid for rid in in_play if str(rid) not in drop]
        # One early wish, such as remote work, can speak against most roles before the work itself
        # has come up. So the opening keeps enough roles to talk about.
        if state.phase == "opening" and len(kept) < DEPTH_ROLES:
            others = self._closest([rid for rid in in_play if rid not in kept])
            kept += others[: DEPTH_ROLES - len(kept)]
            return [rid for rid in in_play if rid in kept]
        # Cut after the latest answer has ruled roles out, so those do not take a place.
        if state.phase == "depth" and len(kept) > DEPTH_ROLES:
            kept = self._closest(kept)[:DEPTH_ROLES]
        return kept
