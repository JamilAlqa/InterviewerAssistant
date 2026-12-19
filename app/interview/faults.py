"""What is wrong with a drafted reply, so that the model can write it once more.

Each fault has a weight: when the second draft has one too, the lighter draft is said. What must
never be said at all is also taken out by code afterwards (`unsayable`).
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.interview.facts import (
    asks_about_authorization,
    asks_authorization,
    tells_authorization,
)
from app.interview.protected import speaks_of_protected
from app.interview.spoken import (
    asked_before,
    count_questions,
    explains_roles,
    is_closing,
    joins_two_things,
    sentences,
)
from app.interview.state import AUTH, InterviewState, TurnDecision


@dataclass(frozen=True)
class Fault:
    kind: str  # for the log
    weight: int
    told: str  # for the model


def severity(faults: list[Fault]) -> list[int]:
    """Compares drafts: the heaviest fault decides, then the next."""
    return sorted((f.weight for f in faults), reverse=True)


def _authorization_again(sentence: str, state: InterviewState) -> bool:
    if AUTH in state.covered_topics:
        return asks_about_authorization(sentence)
    return state.auth_half and asks_authorization(sentence)


def unsayable(state: InterviewState) -> Callable[[str], bool]:
    """Whether a sentence must not reach the candidate in this part of the call."""

    def check(sentence: str) -> bool:
        return (
            speaks_of_protected(sentence)
            or _authorization_again(sentence, state)
            or (state.phase in ("close", "done") and tells_authorization(sentence))
            or (state.phase == "done" and count_questions(sentence) > 0)
        )

    return check


def find_faults(
    d: TurnDecision,
    state: InterviewState,
    earlier: list[str],
    *,
    keys: dict[str, str],
    cannot_say: bool,
    explain_roles: bool,
    may_close: bool,
) -> list[Fault]:
    """`state` is the one the reply belongs to, before the model's report is merged into it;
    `earlier` are the interviewer's lines so far, `keys` the state keys of the must-have labels."""
    if not d.reply.strip():
        return [Fault("blank reply", 100, "It was empty.")]
    out = []
    parts = sentences(d.reply)
    if speaks_of_protected(d.reply) or any(map(speaks_of_protected, parts)):
        out.append(Fault("protected topic", 90, (
            "It touches something personal that you must not mention: citizenship or a visa, "
            "family, age, health, religion, origin, gender, or pay they earn. Leave it out "
            "without a word about it."
        )))  # fmt: skip
    if any(_authorization_again(s, state) for s in parts):
        out.append(Fault("work authorization again", 80, (
            "Ask about sponsorship alone, not about both halves again."
            if state.auth_half and AUTH not in state.covered_topics
            else "Work authorization is already answered. Ask about something else."
        )))  # fmt: skip
    if state.phase in ("close", "done") and any(map(tells_authorization, parts)):
        out.append(Fault("work authorization played back", 80, (
            "Say nothing about work authorization or sponsorship, except that the recruiter will "
            "see the answer."
        )))  # fmt: skip
    asks = count_questions(d.reply)
    if state.phase == "done":
        if asks:
            out.append(Fault("question in the goodbye", 60, "This is the goodbye. Ask nothing."))
        return out
    if asks > 1:
        out.append(Fault("two questions", 30, (
            f"It asks for {asks} things. Keep the one that matters most and drop the rest."
        )))  # fmt: skip
    if state.phase == "close":
        return out
    if state.phase == "depth" and is_closing(d.reply) and not may_close:
        out.append(Fault("closing early", 40, (
            "It is too early to close. Ask about a must-have that is not asked about yet."
        )))  # fmt: skip
    if asks < 2 and joins_two_things(d.reply):
        out.append(Fault("two things joined", 15, (
            "Its question joins two different things. Ask for one of them."
        )))  # fmt: skip
    if old := asked_before(d.reply, earlier):
        out.append(Fault("asked before", 30, (
            f'You already asked "{old}". Ask about something else, or in other words if it was '
            "not answered."
        )))  # fmt: skip
    if explain_roles and not explains_roles(d.reply):
        out.append(Fault("roles not explained", 25, (
            "They want to hear about the roles. First say that there are several open data and AI "
            "roles and that this conversation helps the recruiter see which suit them."
        )))  # fmt: skip
    about = {m: keys[m] for m in d.must_haves_asked if m in keys}
    dug = [m for m, key in about.items() if key in state.last_asked]
    told = set(state.answered) | {keys[a.must_have] for a in d.answered if a.must_have in keys}
    known = [
        m for m, key in about.items()
        if key in state.closed
        or (key in told and key in state.must_haves_asked and key not in state.last_asked)
    ]  # fmt: skip
    if cannot_say and dug:
        out.append(Fault("digging", 30, (
            f"The candidate has just said that they cannot say more about {', '.join(dug)}. "
            "Ask about a different must-have."
        )))  # fmt: skip
    elif about and len(known) == len(about):
        out.append(Fault("already told", 20, (
            f"They have already told you about {', '.join(known)}. Ask about a different must-have."
        )))  # fmt: skip
    return out
