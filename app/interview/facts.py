"""The work authorization question in the interviewer's own lines, and the two halves of a location.
Pure functions over text. What the candidate answers on work authorization is never read here."""

import re
from typing import Literal

# All that is stored, whatever was said. Reading the answer is the scoring's work, from the
# transcript: a pattern that reads "I can't work without sponsorship" wrongly does real harm.
AUTH_ANSWERED = "answered, see the conversation"

# About the person: "authorized changes", "an executive sponsor" and "an authorization service"
# are about their work.
_PERSONAL = (
    r"\bauthori[sz]ed to work\b(?! (?:on|with)\b)"
    r"|\b(?:eligible|allowed|able) to work in the (?:us|united)\b|\blegally work\b"
    r"|(?<!executive )\bsponsorship\b|\bsponsor (?:you|your|a visa)\b"
    r"|\bwork (?:authori[sz]ation|permit)\b|\bright to work\b|\bneed(?:s|ing)? a (?:work )?visa\b"
)
_ABOUT_YOU = re.compile(_PERSONAL, re.IGNORECASE)
_YOU = re.compile(r"\byou(?:r|'\w+)?\b", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.!?]+[.!?]*")
_TOLD_TO = re.compile(r"\b(?:tell me|let me know|confirm)\b", re.IGNORECASE)


def asks_about_authorization(line: str | None) -> bool:
    """Whether the line asks this person about work authorization, or sponsorship alone."""
    for part in _SENTENCE.findall((line or "").replace("\u2019", "'")):
        asks = part.rstrip().endswith("?") or _TOLD_TO.search(part)
        if asks and _YOU.search(part) and _ABOUT_YOU.search(part):
            return True
    return False


_LEFT_TO_RECRUITER = re.compile(
    r"\brecruiter\b.*\b(?:see|has|have|look|review|read|get)s?\b.*\bwork authori[sz]ation\b",
    re.IGNORECASE,
)


def tells_authorization(sentence: str) -> bool:
    """Whether a closing sentence says more on it than that the recruiter will see the answer."""
    if not _ABOUT_YOU.search(sentence):
        return False
    plain = _LEFT_TO_RECRUITER.search(sentence)
    return not plain or bool(re.search(r"sponsor|authori[sz]ed|\bnot?\b|\bneed", sentence, re.I))


_SETUP = re.compile(
    r"\b(?:remote(?:ly)?|hybrid|on-?\s?site|in[- ]person|(?:the |an )?office|from home|wfh|"
    r"flexible|no preference|(?:open to|fine with|any of) (?:any\w*|all|either|both))\b",
    re.IGNORECASE,
)
_PLACE = re.compile(r"\b(?:based|lives?|living|located|coast|area|near|anywhere)\b", re.IGNORECASE)
_MOVES = re.compile(
    r"\brelocat\w+|\b(?:move|moving|commut\w+|travel\w*)\b|\b(?:stay|remain|only) in [A-Z]",
    re.IGNORECASE,
)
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


def speaks_of_location(text: str) -> bool:
    """Whether the words are about a place or a setup at all."""
    return any(p.search(text) for p in (_SETUP, _PLACE, _MOVES))
