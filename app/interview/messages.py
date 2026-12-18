"""What the model is sent: the cached system text and the messages of one turn.

The system text depends only on the set of roles, so it is the same for every candidate who sees
those roles. Operator guidance for the turn goes in a final `system` message; anything written by
the candidate, their resume included, travels in user messages as data.
"""

import json
from pathlib import Path
from uuid import UUID

from app.candidates.schemas import CandidateProfile
from app.interview.state import InterviewState, Line, RoleView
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
}

PHASE_NOTES = {
    "opening": (
        "Cover the topics left, one at a time, in whatever order follows from what was said. If "
        "the last message covers the final topic, go on with a question about their work instead."
    ),
    "narrowing": (
        "Find out which direction fits. Pick something that some of the roles below need and the "
        "others do not, that the candidate has not been asked about, and ask about it plainly: "
        "whether they have done it, or want to. List in drop_roles the roles their own words rule "
        "out."
    ),
    "depth": (
        "Ask for concrete evidence of a must-have not asked about yet, or follow up on a vague "
        "answer. Set ready_to_close when the answers give a recruiter enough to judge."
    ),
    "close": (
        "Play back what you heard in one or two sentences, say that a recruiter reviews "
        "everything and follows up on next steps, and end by asking whether anything is wrong or "
        "missing. Ask no other question, even if topics are left."
    ),
    "done": (
        "This is your last line. Acknowledge what was just said, including any correction, thank "
        "them, and say goodbye. Ask nothing."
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
        out.append("Must-haves:")
        for m in c.must_haves:
            n += 1
            words = visible_keywords(m.recognize_by, roles)
            signs = f" Signs: {s(', '.join(words))}." if words else ""
            out.append(f"- M{n} {s(m.label)}: {s(m.description)}{signs}")
        if c.nice_to_haves:
            out.append(f"Nice to have: {s('; '.join(m.label for m in c.nice_to_haves))}")
    return "\n".join(out) + "\n"


def _background(profile: CandidateProfile, facts: dict[str, str]) -> str:
    data = {"resume": profile.model_dump(), "said_so_far": facts}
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
) -> str:
    lines = [f"Phase: {state.phase}", PHASE_NOTES[state.phase]]
    if state.phase == "opening":
        lines.append(f"Topics left: {', '.join(topics_left)}")
        lines.append(
            "If they do not know, have nothing to add, or did not answer a topic a second time, "
            "put it in topics_declined and do not ask again."
        )
    if state.phase in ("opening", "narrowing", "depth"):
        lines.append("Roles in play, with how close the conversation is to each (a hint only):")
        by_id = {r.id: r for r in roles}
        not_asked: dict[str, list[str]] = {str(rid): [] for rid in state.roles_in_play}
        for label, key in must_have_keys(roles).items():
            rid, index = key.split(":")
            if rid in not_asked and key not in state.must_haves_asked:
                name = by_id[UUID(rid)].card.must_haves[int(index)].label
                not_asked[rid].append(f"{label} {scrub_hidden(name, roles)}")
        for rid in state.roles_in_play:
            title = scrub_hidden(by_id[rid].card.title, roles)
            line = f"- {rid} {title}: {trend[rid]:.2f}"
            if state.phase != "opening":
                line += f". Not asked about yet: {', '.join(not_asked[str(rid)]) or 'none'}"
            lines.append(line)
    if state.phase == "depth" and len(state.roles_in_play) > len(focus):
        titles = ", ".join(scrub_hidden(by_id[rid].card.title, roles) for rid in focus)
        lines.append(f"Ask about one of: {titles}. List in drop_roles any role now ruled out.")
    if short_note:
        lines.append(SHORT_NOTES[short_note])
    if state.phase not in ("close", "done"):
        lines.append(
            "If they asked you something, answer that first in one sentence. Do not say that an "
            "answer was useful, helpful, clear or good. End with one question that asks for one "
            'thing. Stop before any "and how" or "and what".'
        )
        lines.append(f"Time left: about {minutes_left} minutes and {turns_left} answers.")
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
                {"type": "text", "text": _background(profile, state.facts)},
                {"type": "text", "text": f"<answer>\n{candidate_text}\n</answer>"},
            ],
        }
    )
    messages.append({"role": "system", "content": _operator_note(state, roles, **note)})
    return messages
