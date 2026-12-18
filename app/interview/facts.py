"""Two opening facts that code checks or rewrites. Pure functions over the model's short phrases."""

import re
from typing import Literal

_NOT = r"(?:\b(?:not|never|without)\b|n['\u2019]t\b|\b(?:do|does|would|wo|is|are)nt\b)"
_SPONSOR = re.compile(r"\bsponsor\w*", re.IGNORECASE)
# "no" only right before it: speech to text writes "no I would need sponsorship" without a comma.
_NO_SPONSOR = re.compile(
    rf"(?:{_NOT}(?:\s+(?!and\b|but\b|so\b|authori)\w+){{0,4}}?"
    r"|\bno(?:\s+(?:visa|further|need for|need of))?)\s+sponsor\w*",
    re.IGNORECASE,
)
_LATER = re.compile(
    r"(?:\b(?:will|would|may|might)|['\u2019](?:ll|d))\s+(?:\w+\s+)?(?:need|require)|\blater\b",
    re.IGNORECASE,
)
_NEEDS_VISA = re.compile(
    r"\b(?:needs?|requires?|needing)\b[^.;]{0,40}\b(?:visa|transfer|petition)\b", re.IGNORECASE
)
_AUTHORIZED = re.compile(r"\bauthori[sz]ed\b", re.IGNORECASE)
_NOT_AUTHORIZED = re.compile(
    rf"{_NOT}(?:\s+\w+){{0,2}}?\s+authori[sz]ed\b|\bunauthori[sz]ed\b", re.IGNORECASE
)


_ON_AUTHORIZATION = re.compile(
    r"authori[sz]|sponsor|\bvisas?\b|citizen|green\s?card|resident|work permit|"
    r"\bneed (?:it|one|that)\b|\bh[\s-]?(?:1|one)[\s-]?b\b|\b(?:o\s?p\s?t|c\s?p\s?t|e\s?a\s?d)\b",
    re.IGNORECASE,
)


def asks_authorization(line: str | None) -> bool:
    return bool(line and _SPONSOR.search(line) and _AUTHORIZED.search(line) and "?" in line)


def answers_authorization(text: str) -> bool:
    """Whether an answer to that question speaks to it. A question back does not."""
    return bool(_ON_AUTHORIZATION.search(text)) and not text.rstrip().endswith("?")


_HEDGE = re.compile(
    r"\b(?:not sure|unsure|maybe|perhaps|depends|i think|i guess|don['\u2019]?t know|if i)\b",
    re.IGNORECASE,
)


def own_auth_fact(answer: str) -> str:
    """`auth_fact` of the candidate's own answer; "" when they are not sure themselves."""
    if _HEDGE.search(answer):
        return ""
    # Next to the question, "it" is sponsorship.
    return auth_fact(re.sub(r"\bneed (?:it|one|that)\b", "need sponsorship", answer))


def auth_fact(said: str) -> str:
    """What was said about working in the US, as one or two fixed phrases; "" if it is none of them.

    The words themselves are never kept: they name citizenship or a visa, in more spellings than a
    pattern can remove ("H one B", "O P T").
    """
    out = []
    if _NOT_AUTHORIZED.search(said):
        out.append("not authorized to work in the US")
    elif _AUTHORIZED.search(said):
        out.append("authorized to work in the US")
    denied = _NO_SPONSOR.search(said)
    if denied and not _LATER.search(said[denied.end() :]):
        out.append("no sponsorship needed")
    elif _SPONSOR.search(said) or _NEEDS_VISA.search(said):
        out.append("needs sponsorship")
    return ", ".join(out)


_SETUP = re.compile(
    r"\b(?:remote(?:ly)?|hybrid|on-?\s?site|in[- ]person|(?:the |an )?office|from home|wfh|"
    r"flexible|no preference|(?:open to|fine with|any of) (?:any\w*|all|either|both))\b",
    re.IGNORECASE,
)
_PLACE = re.compile(r"\b(?:based|lives?|living|located|coast|area|near|anywhere)\b", re.IGNORECASE)
# Words that can start a phrase with a capital and name no place.
_NO_PLACE = {
    "a", "any", "both", "days", "either", "flexible", "fully", "full", "happy", "in", "likes",
    "looking", "mostly", "needs", "no", "not", "office", "ok", "okay", "only", "open", "prefer",
    "preferably", "preferred", "prefers", "some", "the", "three", "two", "want", "wants", "will",
    "willing", "work", "working", "would", "i", "must", "strictly", "ideally", "hoping", "says",
}  # fmt: skip


def missing_location_part(fact: str) -> Literal["place", "setup"] | None:
    """Which half of "where they are based, and the setup they want" the fact does not have."""
    if not _SETUP.search(fact):
        return "setup"
    rest = re.findall(r"\b[A-Z][\w.]*", _SETUP.sub(" ", fact))
    named = any(w.rstrip(".").lower() not in _NO_PLACE for w in rest)
    return None if named or _PLACE.search(fact) else "place"
