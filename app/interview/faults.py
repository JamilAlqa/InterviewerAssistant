"""What is wrong with a drafted reply, so that the model can write it once more.

Each fault has a weight: when the second draft has one too, the lighter draft is said. What must
never be said at all is also taken out by code afterwards (`unsayable`).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.interview.facts import asks_about_authorization, tells_authorization
from app.interview.protected import speaks_of_protected
from app.interview.spoken import (
    asked_before,
    count_questions,
    explains_roles,
    is_closing,
    joins_two_things,
    sentences,
)
from app.interview.state import InterviewState, TurnDecision


def _labels_wanted(d: TurnDecision, state: InterviewState, open_must_haves: str) -> bool:
    """Whether a question is meant to be for an open must-have. Without its label nobody knows
    later that it was asked."""
    return state.phase in ("narrowing", "depth") and bool(open_must_haves) and not is_closing(
        d.reply
    )  # fmt: skip


_TOO_EARLY = {
    "opening": "It is too early to close. Ask about a topic that is left.",
    "narrowing": (
        "It is too early to close. Ask about something that some of the roles need and the "
        "others do not."
    ),
    "depth": "It is too early to close. Ask about a must-have that is not asked about yet.",
}
# On a turn about their own work: ", and what ..." is a second half, whatever its length.
_SECOND_HALF = re.compile(r",\s*and\s+(?:what|how|why|who|which|when|where)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Fault:
    kind: str  # for the log
    weight: int
    told: str  # for the model


def severity(faults: list[Fault]) -> list[int]:
    """Compares drafts: the heaviest fault decides, then the next."""
    return sorted((f.weight for f in faults), reverse=True)


def unsayable(state: InterviewState, auth_settled: bool) -> Callable[[str], bool]:
    """Whether a sentence must not reach the candidate in this part of the call."""

    def check(sentence: str) -> bool:
        return (
            speaks_of_protected(sentence)
            or (auth_settled and asks_about_authorization(sentence))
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
    auth_settled: bool,
    askable: set[str],
    open_must_haves: str,
    own_work: bool,
    closest: set[str],
) -> list[Fault]:
    """`state` is the one the reply belongs to, before the model's report is merged into it;
    `earlier` are the interviewer's lines so far, `keys` the state keys of the must-have labels,
    `askable` the ids of the roles that questions may be about, and `open_must_haves` what is not
    asked about yet in those, in words for the model. `own_work`: this turn is about work they have
    told about, not about a must-have of another role than the `closest`."""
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
    asks_auth = any(map(asks_about_authorization, parts))
    if auth_settled and asks_auth:
        out.append(Fault("work authorization again", 80, (
            "Work authorization is settled. Ask about something else."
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
    if is_closing(d.reply) and (
        state.phase in ("opening", "narrowing") or (state.phase == "depth" and not may_close)
    ):
        out.append(Fault("closing early", 40, _TOO_EARLY[state.phase]))
    if asks < 2 and joins_two_things(d.reply):
        out.append(Fault("two things joined", 15, (
            "Its question joins two different things. Ask for one of them."
        )))  # fmt: skip
    old = asked_before(d.reply, earlier)
    # What they did not answer may be asked once more. Work authorization is counted elsewhere.
    once_more = not d.answers_last_question and not asked_before(d.reply, earlier[:-1])
    if old and not once_more and not asks_auth:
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
    instead = (
        f"The open must-haves are: {open_must_haves}. Ask about one of these."
        if open_must_haves
        else "Ask about something they enjoy or want to do next."
    )
    if own_work:
        joined = any(
            _SECOND_HALF.search(part.replace("\u2019", "'")) and count_questions(part)
            for part in parts
        )
        if joined and not any(f.kind == "two things joined" for f in out):
            out.append(Fault("two things joined", 15, (
                "Its question joins two things. Ask one thing, with one question word and no "
                'second half after "and".'
            )))  # fmt: skip
        if about and not any(key.split(":")[0] in closest for key in about.values()):
            out.append(Fault("not their own work", 25, (
                f"{', '.join(about)} belongs to another role. This question is about their own "
                "work: ask for one new concrete detail of something they have already told you "
                "about, and name no must-have of another role."
            )))  # fmt: skip
        return out
    if not about and asks and _labels_wanted(d, state, open_must_haves):
        out.append(Fault("no must-have named", 10, (
            "must_haves_asked is empty. A question here is for one of the open must-haves, with "
            "its label in must_haves_asked. If yours is about something else, they have answered "
            f"that already or it does not matter for a role: leave it. {instead}"
        )))  # fmt: skip
    elif about and not any(key.split(":")[0] in askable for key in about.values()):
        out.append(Fault("role is out", 25, (
            f"{', '.join(about)} belongs to a role that gets no more questions. {instead}"
        )))  # fmt: skip
    elif cannot_say and dug:
        out.append(Fault("digging", 30, (
            f"The candidate has just said that they cannot say more about {', '.join(dug)}. "
            f"That is settled. {instead}"
        )))  # fmt: skip
    elif about and len(known) == len(about) and open_must_haves:
        out.append(Fault("already told", 20, (
            f"They have already told you about {', '.join(known)}. {instead}"
        )))  # fmt: skip
    return out
