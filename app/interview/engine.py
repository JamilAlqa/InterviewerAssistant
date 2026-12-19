"""The interview engine: text in, text out. Pure apart from the model and embedding calls.

Code decides the phase before each model call and tells the model which phase to speak in, so the
spoken reply always fits it. What the model reports back (topics, facts, dropped roles) is checked,
stored, and takes effect from the next turn.
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from app.candidates.schemas import CandidateProfile
from app.embeddings.base import Embedder
from app.interview.facts import (
    AUTH_ANSWERED,
    asks_about_authorization,
    missing_location_part,
    read_authorization,
    short_statement,
    speaks_of_authorization,
)
from app.interview.faults import Fault, find_faults, severity, unsayable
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
    asks_about_roles,
    cannot_say_more,
    count_questions,
    drop_hidden,
    drop_sentences,
    explains_roles,
    first_name,
    is_closing,
    is_refusal,
    next_neutral,
    sentences,
)
from app.interview.state import (
    AUTH,
    EMAIL,
    FACT_KEYS,
    OPENING_TOPICS,
    DropRole,
    InterviewFinishedError,
    InterviewState,
    Line,
    Phase,
    Reason,
    RoleView,
    Told,
    Turn,
    TurnDecision,
)
from app.interview.trend import trend_scores
from app.llm.client import LLMClient, LLMError
from app.matching.quotes import find_quote_span, has_content, normalize, sentence_around

log = logging.getLogger(__name__)

LOCATION = "location_work_model"

MAX_TURNS = 30
MAX_ACTIVE_S = 20 * 60
MAX_EXCHANGE_S = 3 * 60  # the most one exchange adds to the active time
MAX_FAILURES = 3
EMBED_TIMEOUT_S = 5.0
TURN_BUDGET_S = 20.0  # for the reply and its second try together
MIN_RETRY_S = 5.0  # with less left, a second try would mostly be cut off
DEPTH_ROLES = 3
MAX_OPENING_TURNS = 12
MAX_NARROWING_TURNS = 8
MIN_DEPTH_ANSWERS = 4  # before that the model's word alone does not end the depth part
MAX_DEPTH_ANSWERS = 10
GENERAL_ANSWERS = 3  # about the person, once no role is left; then the close

_DENIES = re.compile(r"\b(?:no|not|never|nope|none|neither)\b|n['\u2019]t\b", re.IGNORECASE)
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
        self._timer = time.monotonic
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
        self._read_authorization(candidate_text)
        next_state = self.state.model_copy(deep=True)
        next_state.phase = self._next_phase()
        short_note = self._short_note(candidate_text, next_state.phase)

        try:
            decision = await self._decide(candidate_text, next_state, short_note)
        except LLMError as err:
            log.warning("interview turn fell back: %s", err)
            text = self._fall_back(next_state.phase)
        else:
            text, as_written = self._spoken(decision.reply, next_state)
            if not as_written:  # its question was replaced by a neutral, open one
                decision.open_question, decision.must_haves_asked = True, []
            next_state.followed_up = as_written and short_note == "follow_up"
            next_state.failures = 0
            if next_state.phase == "narrowing":
                next_state.narrowing_turns += 1
            if self._wants_roles(candidate_text, next_state.phase) and explains_roles(text):
                next_state.roles_explained = True
            self._apply(decision, next_state, candidate_text)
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

    def _closest(self, s: InterviewState, role_ids: list[UUID]) -> list[UUID]:
        """What they say they have done counts first. The embedding only sees similar words."""
        done = [k.split(":")[0] for k, told in s.answered.items() if told.has_done]
        return sorted(
            role_ids, key=lambda rid: (done.count(str(rid)), self.trend[rid]), reverse=True
        )

    def _best(self, s: InterviewState) -> list[UUID]:
        """The roles that depth is about: the closest, and any that a correction brought back."""
        back = [rid for rid in s.restored_roles if rid in s.roles_in_play]
        others = self._closest(s, [rid for rid in s.roles_in_play if rid not in back])
        return self._closest(s, [*others[:DEPTH_ROLES], *back])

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

    def _read_authorization(self, answer: str) -> None:
        """Cover work authorization as soon as it is answered, whatever the model reports: asking
        for it again after an answer is the one thing that must not happen."""
        if AUTH in self.state.covered_topics or not asks_about_authorization(self._last_line()):
            return
        heard = read_authorization(answer)
        if not heard:
            return
        state = self.state.model_copy(deep=True)
        if heard == "half" and not state.auth_half:
            state.auth_half = True  # one question about sponsorship alone, then it is settled
        else:
            state.facts[AUTH] = AUTH_ANSWERED
            self._cover(state, [])
        self.state = state

    def _wants_roles(self, answer: str, phase: Phase) -> bool:
        open_call = phase not in ("close", "done") and not self.state.roles_explained
        return open_call and asks_about_roles(answer)

    def _seconds_left(self) -> float:
        return max(0.0, MAX_ACTIVE_S - self.state.active_seconds)

    def _all_asked(self, s: InterviewState, role_ids: list[UUID]) -> bool:
        ids = {str(rid) for rid in role_ids}
        needed = {k for k in self._must_haves.values() if k.split(":")[0] in ids}
        return needed <= set(s.must_haves_asked)

    def _may_close(self, s: InterviewState) -> bool:
        """Whether depth may end when the model thinks so: not while the closest role has a
        must-have that was never asked about."""
        if s.phase != "depth" or not self._all_asked(s, self._closest(s, s.roles_in_play)[:1]):
            return False
        return s.depth_answers >= MIN_DEPTH_ANSWERS or self._all_asked(s, s.roles_in_play)

    def _next_phase(self) -> Phase:
        s = self.state
        if s.phase == "close":
            return "done"
        if s.turn_count >= MAX_TURNS or not self._seconds_left():
            return "close"
        if not s.roles_in_play:
            return "close" if s.general_answers >= GENERAL_ANSWERS else "depth"
        if s.phase == "depth":
            over = s.depth_answers >= MAX_DEPTH_ANSWERS or self._all_asked(s, s.roles_in_play)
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

    async def _decide(
        self, text: str, state: InterviewState, short_note: str | None
    ) -> TurnDecision:
        """The model's report and its reply. A faulty reply gets one second try within the time of
        the turn. Only the reply and what belongs to it can come from the second draft: the report
        on the candidate's answer is the first one's."""
        ends = self._timer() + TURN_BUDGET_S
        first = await self._ask(text, state, short_note, seconds=TURN_BUDGET_S)
        faults = self._faults(first, state, text, short_note)
        chosen = first
        if faults:
            left = ends - self._timer()
            why = ", ".join(f.kind for f in faults)
            if left < MIN_RETRY_S:
                log.warning("no second try in %s (%s): %.1f s left", state.phase, why, left)
            else:
                chosen, outcome = await self._second_try(first, faults, text, state, short_note,
                                                         seconds=left)  # fmt: skip
                log.warning("second try in %s (%s): %s", state.phase, why, outcome)
        if not chosen.reply.strip():
            raise LLMError("the reply was blank")
        return chosen

    async def _second_try(
        self, first: TurnDecision, faults: list[Fault], text: str, state: InterviewState,
        short_note: str | None, seconds: float,
    ) -> tuple[TurnDecision, str]:  # fmt: skip
        """The draft with the lesser fault, and what came of the try, for the log."""
        told = " ".join(f.told for f in faults)
        correction = f'Your draft of this reply was: "{first.reply}" {told} Write it again.'
        try:
            second = await self._ask(text, state, short_note, correction, seconds=seconds)
        except LLMError as err:
            return first, f"failed, {err}"
        merged = first.model_copy(
            update={
                "reply": second.reply,
                "ask_about": second.ask_about,
                "must_haves_asked": second.must_haves_asked,
                "open_question": second.open_question,
            }
        )
        still = self._faults(merged, state, text, short_note)
        if severity(still) > severity(faults):
            return first, f"kept the first, the second had {', '.join(f.kind for f in still)}"
        return merged, f"used, with {', '.join(f.kind for f in still) or 'no fault'}"

    def _faults(
        self, d: TurnDecision, state: InterviewState, text: str, short_note: str | None
    ) -> list[Fault]:
        return find_faults(
            d,
            state,
            [x.text for x in self.history if x.speaker == "interviewer"],
            keys=self._must_haves,
            cannot_say=short_note == "leave_it",
            explain_roles=self._wants_roles(text, state.phase),
            may_close=self._may_close(state),
        )

    async def _ask(
        self, text: str, state: InterviewState, short_note: str | None, correction: str = "",
        *, seconds: float,
    ) -> TurnDecision:  # fmt: skip
        call = self._llm.parse(
            purpose="interview_turn",
            system=render_system(self._roles),
            messages=render_messages(
                self.history,
                text,
                self._profile,
                state,
                self._roles,
                trend=self.trend,
                focus=self._best(state),
                explain_roles=self._wants_roles(text, state.phase),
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
        try:
            return await asyncio.wait_for(call, seconds)
        except TimeoutError as err:
            raise LLMError(f"no reply within {seconds:.1f} s") from err

    def _last_line(self) -> str | None:
        return next((x.text for x in reversed(self.history) if x.speaker == "interviewer"), None)

    def _spoken(self, reply: str, state: InterviewState) -> tuple[str, bool]:
        """What is said, and whether the model's own question is still in it. Whatever the drafts
        were, a sentence that must never be said is taken out here."""
        reply, phase = " ".join(reply.split()), state.phase
        bad = unsayable(state)
        hit = bad(reply) or any(map(bad, sentences(reply)))
        text = drop_sentences(reply, bad) if hit else reply
        text = drop_hidden(text, self._roles)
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
        so, or when they were declined. Work authorization and a location with both halves need
        no word from the model."""
        facts = state.facts
        complete = {k for k in facts if k != LOCATION or not missing_location_part(facts[k])}
        state.withheld_topics = [
            t for t in FACT_KEYS if t in state.withheld_topics and t not in facts
        ]
        state.declined_topics = [
            t for t in FACT_KEYS if t in state.declined_topics and t not in complete
        ]
        answered = {*complete, *state.withheld_topics}
        both_halves = complete & {LOCATION}
        covered = (answered & {*claimed, AUTH}) | both_halves | set(state.declined_topics)
        state.covered_topics += [
            t for t in FACT_KEYS if t in covered and t not in state.covered_topics
        ]

    def _apply(self, d: TurnDecision, state: InterviewState, answer: str) -> None:
        """Merge the model's report on the answer into the state, ignoring anything it made up."""
        said = [*(x.text for x in self.history if x.speaker == "candidate"), answer]
        if AUTH in d.topics_covered or any(f.key == AUTH for f in d.facts):
            asked = asks_about_authorization(self._last_line()) and not state.auth_half
            if any(map(speaks_of_authorization, said)) or (asked and short_statement(answer)):
                state.facts[AUTH] = AUTH_ANSWERED
        for fact in d.facts:
            key, value = fact.key, fact.value.strip()
            if key == AUTH:
                continue  # what was said about it is never written down here
            if key == EMAIL:
                value = value.rstrip(".,;")
                if not _ADDRESS.fullmatch(value):
                    continue
            elif value:
                value = remove_protected(value)
                if not value and key in FACT_KEYS and key not in state.facts:
                    state.withheld_topics.append(key)
            if key == LOCATION and value:
                value = self._whole_location(state.facts.get(key, ""), value)
            if key in FACT_KEYS and value:
                state.facts[key] = value
        state.declined_topics += d.topics_declined
        self._cover(state, d.topics_covered)

        def keys(labels: list[str]) -> list[str]:
            return [self._must_haves[m] for m in labels if m in self._must_haves]

        for a in d.answered:
            if key := self._must_haves.get(a.must_have):
                state.answered[key] = Told(note=remove_protected(a.note), has_done=a.has_done)
        state.last_asked = keys(d.must_haves_asked)
        finished = keys(d.nothing_more_on)
        asked = [*state.must_haves_asked, *finished, *state.last_asked]
        state.must_haves_asked = list(dict.fromkeys(asked))
        # The question after a full answer was the one follow-up.
        finished += [k for k in state.last_asked if k in state.answered]
        state.closed = list(dict.fromkeys([*state.closed, *finished]))

        before = state.roles_in_play
        self._restore(state, d, answer)
        drop = self._ruled_out(state, d, said)
        state.roles_in_play = self._still_in_play(state, drop)
        if state.phase == "opening":
            named = {str(r) for r in state.held_roles} | set(state.drop_reasons)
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

    def _restore(self, state: InterviewState, d: TurnDecision, answer: str) -> None:
        """Bring back the roles for which the latest answer takes back what ruled them out."""
        if state.phase not in ("narrowing", "depth"):
            return
        out = {str(rid): rid for rid in state.role_ids if rid not in state.roles_in_play}
        for r in d.restore_roles:
            if r.role in out and find_quote_span(r.words, answer) and has_content(r.words, []):
                rid = out.pop(r.role)
                state.roles_in_play = [
                    x for x in state.role_ids if x in state.roles_in_play or x == rid
                ]
                state.restored_roles.append(rid)
                state.drop_reasons.pop(r.role, None)

    def _ruled_out(self, state: InterviewState, d: TurnDecision, said: list[str]) -> set[str]:
        """The roles to drop: each for words the candidate really said. The closest role takes two
        reasons from different answers, or a refusal of its work or place."""
        closest = {str(rid) for rid in self._closest(state, state.roles_in_play)[:1]}
        in_play = {str(rid) for rid in state.roles_in_play}
        back = {r.role for r in d.restore_roles}
        out = set()
        for drop in d.drop_roles:
            if drop.role not in in_play or drop.role in back:
                continue
            reason = self._reason(drop, said)
            if reason is None:
                log.info("ignored a drop without the candidate's words")
                continue
            reasons = state.drop_reasons.setdefault(drop.role, [])
            if all(
                reason.answer != r.answer and normalize(reason.words) != normalize(r.words)
                for r in reasons
            ):
                reasons.append(reason)
            sentence = said[reason.answer]
            span = find_quote_span(drop.words, sentence)
            start, end = sentence_around(sentence, span)
            refused = drop.refuses and is_refusal(sentence[start:end])
            if drop.role not in closest or refused or len(reasons) > 1:
                out.add(drop.role)
        return out

    @staticmethod
    def _reason(drop: DropRole, said: list[str]) -> Reason | None:
        """Where the candidate said the words, the latest place first. A bare "no" only says
        something about the latest question."""
        bare = not has_content(drop.words, [])
        if bare and not _DENIES.search(drop.words):
            return None
        for n in reversed(range(len(said))):
            if find_quote_span(drop.words, said[n]):
                return Reason(answer=n, words=drop.words)
            if bare:
                return None
        return None

    def _still_in_play(self, state: InterviewState, drop: set[str]) -> list[UUID]:
        """The roles left after the drops. `state.phase` is the part this reply belongs to."""
        in_play = state.roles_in_play
        if state.phase in ("close", "done"):  # nothing more is asked about a role
            return in_play
        kept = [rid for rid in in_play if str(rid) not in drop]
        # One early wish, such as remote work, can speak against most roles before the work itself
        # has come up. So the opening keeps enough roles to talk about.
        if state.phase == "opening" and len(kept) < DEPTH_ROLES:
            others = self._closest(state, [rid for rid in in_play if rid not in kept])
            kept += others[: DEPTH_ROLES - len(kept)]
            return [rid for rid in in_play if rid in kept]
        # Cut after the latest answer has ruled roles out, so those do not take a place.
        if state.phase == "depth" and len(kept) > DEPTH_ROLES:
            kept = self._best(state.model_copy(update={"roles_in_play": kept}))
        return kept
