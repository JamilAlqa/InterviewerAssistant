"""Two opening topics that code checks: whether work authorization was answered, and which half of
the location is missing. Pure functions over text."""

import re
from typing import Literal

# All that is stored, whatever was said. Reading the answer is the scoring's work, from the
# transcript: a pattern that reads "I can't work without sponsorship" wrongly does real harm.
AUTH_ANSWERED = "answered, see the conversation"

_SPONSOR = re.compile(r"\bsponsor\w*", re.IGNORECASE)
_AUTHORIZED = re.compile(r"\bauthori[sz]ed\b", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.!?]+[.!?]*")
_ASKS_BACK = re.compile(
    r"\W*(?:(?:sorry|well|um|uh|so|but|and|okay|ok|wait)\W+)*"
    r"(?:what|how|why|which|who|when|can you|"
    r"could you|do you|does|did you|is (?:that|it|this|there)|are you|(?:i am|i'm) not sure what|"
    r"(?:i don't|i do not) (?:know|understand) what)\b",
    re.IGNORECASE,
)
# Words for the subject itself.
_ON_SUBJECT = re.compile(
    r"authori[sz]|sponsor|\bvisas?\b|citizen|green\s?card|\bresident\b|\bwork permit|"
    r"\bh[\s-]*(?:1|one)[\s-]*b\b|\b(?:o\s?p\s?t|c\s?p\s?t|e\s?a\s?d)\b",
    re.IGNORECASE,
)
# What is an answer only right after the question: "Yes I am", "I'd need it", "born here".
_IN_REPLY = re.compile(
    r"^\W*(?:(?:uh|um|well|so|oh|honestly|okay|ok|sure)\W+)*"
    r"(?:yes|yeah|yep|yup|no|nope|nah|neither|nothing|currently|not (?:at|now|yet|right|currently)|"
    r"both|correct|absolutely|of course|i am|i'm (?:good|fine|all set)|i do|i don't|i would|"
    r"i will)\b"
    r"|\bneed (?:it|one|that)\b|\bborn\b|\bpassport\b|\beligible\b|\blegal\w*\b|\bpermit\b|"
    r"\bpapers\b|\ball set\b|\bgood to go\b|\bno (?:issues?|restrictions?|problems?)\b|"
    r"\btransfer\b|\bright to work\b|\bwork here\b|\bimmigra\w+|\bnaturali[sz]ed\b|"
    r"\b(?:t\s?n|f[\s-]?(?:1|one)|j[\s-]?(?:1|one)|l[\s-]?(?:1|one)|stem)\b",
    re.IGNORECASE,
)
_YES_AND_NO = re.compile(
    r"\W*(?:(?:well|um|uh|so|oh|honestly|kind of|sort of)\W+)*"
    r"(?:yes|yeah|yep)\W+(?:and\W+|but\W+)?(?:no|nope)\W*",
    re.IGNORECASE,
)


def _statements(text: str) -> str:
    """The text without its questions: those with a question mark, and those speech to text wrote
    without one."""
    text = text.replace("\u2019", "'")
    parts = [m.group().strip() for m in _SENTENCE.finditer(text)]
    return " ".join(p for p in parts if p and not p.endswith("?") and not _ASKS_BACK.match(p))


def asks_authorization(line: str | None) -> bool:
    """Whether the line puts the one work authorization question, with both halves."""
    return bool(line and "?" in line and _SPONSOR.search(line) and _AUTHORIZED.search(line))


def asks_about_authorization(line: str | None) -> bool:
    """Whether the line asks anything about it, such as sponsorship alone."""
    return bool(line and "?" in line and (_SPONSOR.search(line) or _AUTHORIZED.search(line)))


def read_authorization(answer: str) -> Literal["answered", "half"] | None:
    """What an answer to that question amounts to: "half" is a bare "yes and no", which leaves open
    which of the two it was. A question back, or another subject, is no answer."""
    said = _statements(answer)
    if _YES_AND_NO.fullmatch(said):
        return "half"
    return "answered" if _ON_SUBJECT.search(said) or _IN_REPLY.search(said) else None


def short_statement(answer: str) -> bool:
    """A few words that are no question, such as "Sure am.": what the model takes for an answer
    right after the question then is one."""
    return 0 < len(_statements(answer).split()) <= 5


def speaks_of_authorization(text: str) -> bool:
    """Whether a candidate's line says something about it without having been asked."""
    return bool(_ON_SUBJECT.search(_statements(text)))


_TELLS = re.compile(r"sponsor|\bauthori[sz]|\bwork permit", re.IGNORECASE)
_LEFT_TO_RECRUITER = re.compile(
    r"\brecruiter\b.*\b(?:see|has|have|look|review|read|get)s?\b.*\bwork authori[sz]ation\b",
    re.IGNORECASE,
)


def tells_authorization(sentence: str) -> bool:
    """Whether a closing sentence says more on it than that the recruiter will see the answer."""
    if not _TELLS.search(sentence):
        return False
    plain = _LEFT_TO_RECRUITER.search(sentence)
    return not plain or bool(re.search(r"sponsor|authori[sz]ed|\bnot?\b|\bneed", sentence, re.I))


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
