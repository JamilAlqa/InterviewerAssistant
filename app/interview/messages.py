"""What the model is sent: the cached system text and the messages of one turn.

The system text depends only on the set of roles, so it is the same for every candidate who sees
those roles. Operator guidance for the turn goes in a final `system` message; anything written by
the candidate, their resume included, travels in user messages as data.
"""

import json
import re
from pathlib import Path
from uuid import UUID

from app.candidates.schemas import CandidateProfile
from app.interview.facts import missing_location_part
from app.interview.state import AUTH, InterviewState, Line, RoleView
from app.roles.names import drop_client_keywords, scrub_client_name

PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "interviewer.md"

SHORT_NOTES = {
    "follow_up": (
        "The last answer was only a word or two. Follow up once on the same subject, with an "
        "easier or more concrete question."
    ),
    "move_on": (
        "The last answer was short again after a follow-up. Move on to something else without "
        "remarking on it."
    ),
    "leave_it": (
        "The candidate has said that they cannot say more about that. Leave it, put its must-have "
        "in nothing_more_on, and ask about a different must-have, in a different area of work."
    ),
}

_MISSING = {
    "setup": "the setup they want, remote, hybrid or onsite",
    "place": "where they are based",
}

DROP_FIRST = (
    "First look at the latest answer: if it says that they do not do the main work of a role, or "
    "do not want it, put that role in drop_roles now with their words, and ask about something "
    "another role needs. One missing skill does not rule a role out. If their whole field is a "
    "different one and they have done no data, software or AI work, put every role in drop_roles "
    "now and ask about the person instead."
)

# Openers that carry nothing. One now and then is natural, one before every question is a tic.
_FILLER = re.compile(
    r"(?:thanks|thank you|okay|ok|got it|understood|sure|noted|fair enough|no problem|great|"
    r"all right|alright|right|makes sense)\b",
    re.IGNORECASE,
)

PHASE_NOTES = {
    "opening": (
        "Cover the topics left, one at a time, in whatever order follows from what was said. If "
        "the last message covers the final topic, go on with a question about their work instead."
    ),
    "narrowing": (
        "Find out which direction fits. Pick something that some of the roles below need and the "
        "others do not, that the candidate has not been asked about, and ask about it plainly: "
        "whether they have done it, or want to."
    ),
    "depth": (
        "Take one must-have that is listed below as not asked about yet, and ask for a concrete "
        "example of it. One follow-up on the same must-have is fine when the answer was vague and "
        "they seem to have more to tell, but never the same question in other words. When nothing "
        "suggests that they have done such work, ask plainly whether they have."
    ),
    "no_role": (
        "None of the roles is left, so no more questions about tools or requirements. Do not say "
        "so. Ask one plain question about the person: what they do and what they want next, which "
        "part of their work they like most, or what they would like to learn."
    ),
    "close": (
        "Play back what you heard in one or two sentences, say that a recruiter reviews "
        "everything and follows up on next steps, and end by asking whether anything is wrong or "
        "missing. Ask no other question, even if topics are left. Leave out work authorization."
    ),
    "done": (
        "This is your last line. Write only a thank you with their name, and that a recruiter "
        "reviews the conversation and follows up on next steps. Nothing about what they said, not "
        "even a correction: it is all in the conversation. Ask nothing."
    ),
}


def scrub_hidden(text: str, roles: list[RoleView]) -> str:
    """Replace the client name of every non-public role."""
    for r in roles:
        if r.client_name and not r.is_public:
            text = scrub_client_name(text, r.client_name)
    return text


def visible_keywords(keywords: list[str], roles: list[RoleView]) -> list[str]:
    """The keywords that do not name the client of any non-public role."""
    for r in roles:
        if not r.is_public:
            keywords = drop_client_keywords(keywords, r.client_name)
    return keywords


def must_have_keys(roles: list[RoleView]) -> dict[str, str]:
    """Short labels the model uses (M1, M2, ...) to state keys, numbered across the sorted roles."""
    keys = [f"{r.id}:{i}" for r in roles for i in range(len(r.card.must_haves))]
    return {f"M{n}": key for n, key in enumerate(keys, start=1)}


def render_system(roles: list[RoleView]) -> str:
    """Instructions plus the role list. `roles` must be sorted by id."""
    out = [PROMPT_PATH.read_text().strip(), "\n# Open roles"]
    n = 0
    for r in roles:
        c = r.card

        def s(text: str) -> str:
            return " ".join(scrub_hidden(text, roles).split())

        out.append(f"\n## Role {r.id}")
        out.append(f"{s(c.title)}. Level: {s(c.seniority)}. Location: {s(c.location)}. "
                   f"Work model: {s(c.work_model)}.")  # fmt: skip
        if r.client_name and r.is_public:
            out.append(f"Client: {s(r.client_name)}")
        out.append(f"Summary: {s(c.public_summary)}")
        out.append("Must-haves, the main one first:")
        for m in c.must_haves:
            n += 1
            words = visible_keywords(m.recognize_by, roles)
            signs = f" Signs: {s(', '.join(words))}." if words else ""
            out.append(f"- M{n} {s(m.label)}: {s(m.description)}{signs}")
        if c.nice_to_haves:
            out.append(f"Nice to have: {s('; '.join(m.label for m in c.nice_to_haves))}")
    return "\n".join(out) + "\n"


EXPLAIN_ROLES = (
    "They want to hear about the roles. Begin with that: say that there are several open data and "
    "AI roles and that this conversation helps the recruiter see which suit them, with a few words "
    "on the kinds of work. Then ask your question."
)


def _background(
    profile: CandidateProfile, state: InterviewState, keys: dict[str, str]
) -> str:
    told = {
        label: f"{'has done it' if t.has_done else 'has not done it'}: {t.note}".rstrip(": ")
        for label, key in keys.items()
        if (t := state.answered.get(key))
    }
    data = {"resume": profile.model_dump(), "said_so_far": state.facts, "already_told": told}
    return (
        "<background_data>\n"
        + json.dumps(data, ensure_ascii=False, sort_keys=True)
        + "\n</background_data>"
    )


def _operator_note(
    state: InterviewState,
    roles: list[RoleView],
    trend: dict[UUID, float],
    focus: list[UUID],
    topics_left: list[str],
    short_note: str | None,
    turns_left: int,
    minutes_left: int,
    last_line: str | None,
    open_must_haves: str,
    askable: set[str],
    auth_questions: int,
    explain_roles: bool = False,
    correction: str = "",
) -> str:
    no_role = state.phase in ("narrowing", "depth") and not state.roles_in_play
    lines = [f"Phase: {state.phase}", PHASE_NOTES["no_role" if no_role else state.phase]]
    if state.phase == "opening":
        place = state.facts.get("location_work_model")
        missing = missing_location_part(place) if place else None
        part = "first only where they are based"
        if missing:
            part = f"still missing: {_MISSING[missing]}"
        parts = {"location_work_model": part}
        if auth_questions:
            parts[AUTH] = (
                "asked once. If they replied to it in any way, set work_authorization to answered "
                "and go on to the next topic. Only if they said nothing about it, ask once more, "
                'and after a bare "yes and no" ask about sponsorship alone'
            )
        left = [f"{t} ({parts[t]})" if t in parts else t for t in topics_left]
        lines.append(f"Topics left: {', '.join(left)}")
        lines.append(
            "One of these may have been answered before: then send its fact now, and do not ask."
        )
        lines.append(
            "If they do not know, have nothing to add, or did not answer a topic a second time, "
            "put it in topics_declined and do not ask again."
        )
    if state.phase in ("opening", "narrowing", "depth") and not no_role:
        lines.append("Roles in play, with how close the conversation is to each (a hint only):")
        by_id = {r.id: r for r in roles}
        not_asked: dict[str, list[str]] = {str(rid): [] for rid in state.roles_in_play}
        for label, key in must_have_keys(roles).items():
            rid, index = key.split(":")
            known = key in state.must_haves_asked or key in state.answered
            if rid in not_asked and not known:
                name = by_id[UUID(rid)].card.must_haves[int(index)].label
                not_asked[rid].append(f"{label} {scrub_hidden(name, roles)}")
        for rid in state.roles_in_play:
            title = scrub_hidden(by_id[rid].card.title, roles)
            line = f"- {rid} {title}: {trend[rid]:.2f}"
            if str(rid) not in askable:
                line += ". No more questions for this one"
            elif state.phase != "opening":
                line += f". Not asked about yet: {', '.join(not_asked[str(rid)]) or 'none'}"
            lines.append(line)
        lines.append(
            f"Open must-haves: {open_must_haves}. Questions about their work go to these only."
            if open_must_haves
            else "Open must-haves: none. Ask for one more concrete detail of work they have done."
        )
    labels = [label for label, key in must_have_keys(roles).items() if key in state.last_asked]
    if labels and state.phase not in ("close", "done") and not no_role:
        names = []
        for label in labels:
            rid, index = must_have_keys(roles)[label].split(":")
            must = by_id[UUID(rid)].card.must_haves[int(index)]
            names.append(f"{label} {scrub_hidden(must.label, roles)}")
        lines.append(
            f"Your last question was about {', '.join(names)}. If the latest answer says yes with "
            "an example, or says no, put it under that same label in answered."
        )
    if state.phase in ("narrowing", "depth") and not no_role:
        lines.append(DROP_FIRST)
        if held := [by_id[r].card.title for r in state.held_roles if r in state.roles_in_play]:
            lines.append(
                f"Seemed to be ruled out earlier: {scrub_hidden(', '.join(held), roles)}. Drop "
                "each one whose main work they do not do. Keep one that was only a matter of place "
                "or setup."
            )
        if state.phase == "depth" and focus and not_asked[str(focus[0])]:
            closest = scrub_hidden(by_id[focus[0]].card.title, roles)
            lines.append(
                f"{closest} is the closest so far. Ask about its must-haves first: "
                f"{', '.join(not_asked[str(focus[0])])}."
            )
    if state.phase in ("opening", "narrowing", "depth"):
        if out := [r.card.title for r in roles if r.id not in state.roles_in_play]:
            lines.append(
                f"No longer in play: {scrub_hidden(', '.join(out), roles)}. If the latest answer "
                "takes back what spoke against one of them, put it in restore_roles."
            )
    if state.phase == "depth" and len(state.roles_in_play) > len(focus):
        titles = ", ".join(scrub_hidden(by_id[rid].card.title, roles) for rid in focus)
        lines.append(f"Ask about one of: {titles}. List in drop_roles any role now ruled out.")
    if explain_roles:
        lines.append(EXPLAIN_ROLES)
    if short_note:
        lines.append(SHORT_NOTES[short_note])
    if state.phase not in ("close", "done"):
        lines.append(
            "If they asked you something, answer that first in one sentence. Otherwise go straight "
            'to your question, or put two or three neutral words before it, such as "Thanks." or '
            '"Okay.", and no comment on the answer or on which role it is for. '
            'Ask for one thing, and stop before any "and how" or "and what".'
        )
        if last_line and _FILLER.match(last_line):
            lines.append(
                "Your last reply opened with a filler word. Begin this one with the question "
                "itself."
            )
        lines.append("The call goes on after this, so do not sum up or wind down yet.")
        lines.append(f"Time left: about {minutes_left} minutes and {turns_left} answers.")
    if correction:
        lines.append(correction)
    return "\n".join(lines)


def render_messages(
    history: list[Line],
    candidate_text: str,
    profile: CandidateProfile,
    state: InterviewState,
    roles: list[RoleView],
    **note,
) -> list[dict]:
    """The conversation, the new answer with its background data, then the operator note."""
    messages: list[dict] = [{"role": "user", "content": "(The candidate has joined.)"}]
    for line in history:
        role = "assistant" if line.speaker == "interviewer" else "user"
        messages.append({"role": role, "content": line.text})
    messages.append(
        {
            "role": "user",
            "content": [
                {"type": "text", "text": _background(profile, state, must_have_keys(roles))},
                {"type": "text", "text": f"<answer>\n{candidate_text}\n</answer>"},
            ],
        }
    )
    last = next((x.text for x in reversed(history) if x.speaker == "interviewer"), None)
    told = _operator_note(state, roles, last_line=last, **note)
    messages.append({"role": "system", "content": told})
    return messages
