"""Work authorization as the candidate said it in the interview. Pure functions.

`signals.work_auth` reads resumes and gets the words but not the answers; this reads spoken
answers on top of it: the answer to "Are you authorized to work in the US, and would you need
sponsorship?", negation ("I wouldn't need sponsorship"), a bare "yes", and people who need
sponsorship. Only the candidate's own turns count, never the interviewer's words. The result is a
flag for the recruiter and never part of a score.
"""

import re
from dataclasses import dataclass, field

from app.interview.protected import mentions_protected
from app.matching.quotes import is_bare_answer
from app.matching.signals import work_auth

_QUESTION = re.compile(
    r"authori[sz]ed to work|work authori[sz]ation|sponsorship|legally (?:able|allowed)", re.I
)
_TOPIC = re.compile(
    r"authori[sz]|sponsor|visa|citizen|green\s?card|permanent resident|"
    r"work in the (?:us|u\.s|united states)|h-?1b|\bopt\b|\bcpt\b|f-?1\b",
    re.I,
)
_CLAUSE = re.compile(r"\s*(?:[,;]\s*|\s+but\s+|\s+and\s+)")
_STRONG_YES = re.compile(r"citizen|green\s?card|permanent resident|sponsorship", re.I)
_NOT_AUTHORIZED = re.compile(
    r"(?:\bno|\bnot|n['\u2019]t|\bnever)\s+(?:\w+\s+){0,2}(?:work authori[sz]ation|authori[sz]ed|"
    r"(?:legally )?(?:eligible|allowed|permitted|able) to work)",
    re.I,
)
_AUTHORIZED = re.compile(r"(?:eligible|allowed|permitted|able) to work|work authori[sz]ation", re.I)
# Words that give the answer away even when the sentence is only about the answer's reason.
_PRIVATE = re.compile(
    r"citizen|green\s?card|visa|h-?1b|h-?4|\bopt\b|\bcpt\b|\bead\b|f-?1|permanent resident|"
    r"naturali[sz]ed",
    re.I,
)

_AGREEING = ("yes", "yeah", "yep", "yup", "sure", "i")
POSITIVE, NEGATIVE, WEAK = "positive", "negative", "weak"


@dataclass
class WorkAuthReading:
    authorized: bool | None = None  # True: can work without sponsorship; False: cannot
    evidence: str | None = None  # the sentence, or "Stated in answer N" when it names a visa
    turn_n: int | None = None
    verify: list[str] = field(default_factory=list)


def _clause_kind(clause: str) -> str | None:
    """POSITIVE (works without sponsorship), NEGATIVE (does not), WEAK (authorized, no more)."""
    if _NOT_AUTHORIZED.search(clause):
        return NEGATIVE
    status, _ = work_auth(clause)
    if status == "no":
        return NEGATIVE
    if status == "yes":
        return POSITIVE if _STRONG_YES.search(clause) else WEAK
    return WEAK if _AUTHORIZED.search(clause) else None


def _sentence_kinds(sentence: str) -> set[str]:
    return {k for c in _CLAUSE.split(sentence) if c.strip() and (k := _clause_kind(c))}


def _turns_phrase(turns: list[int]) -> str:
    turns = sorted(set(turns))
    return f"turn {turns[0]}" if len(turns) == 1 else f"turns {turns[0]} and {turns[1]}"


def _stored(sentence: str, turn_n: int) -> str:
    """The sentence, unless it names citizenship or a visa: then only where it was said."""
    if mentions_protected(sentence) or _PRIVATE.search(sentence):
        return f"Stated in answer {turn_n}"
    return sentence.strip()


def read_work_auth(turns: list[tuple[int, str, str]]) -> WorkAuthReading:
    """Read the candidate's statements. `turns` are (n, speaker, text) in order."""
    positive: list[tuple[int, str]] = []
    negative: list[tuple[int, str]] = []
    weak = False
    unclear = False
    for idx, (n, speaker, text) in enumerate(turns):
        if speaker != "candidate":
            continue
        asked = turns[idx - 1][2] if idx and turns[idx - 1][1] == "interviewer" else ""
        question = bool(_QUESTION.search(asked))
        found = False
        for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
            kinds = _sentence_kinds(sentence)
            found |= bool(kinds)
            if NEGATIVE in kinds:
                negative.append((n, sentence))
            elif POSITIVE in kinds:
                positive.append((n, sentence))
            elif WEAK in kinds:
                weak = True
        if found or not question:
            continue
        words = re.findall(r"[\w']+", text.lower())
        if is_bare_answer(text) and words and words[0] in _AGREEING:
            weak |= "authori" in asked.lower()
            unclear |= "authori" not in asked.lower()
        elif is_bare_answer(text) or _TOPIC.search(text):
            unclear = True  # "No." could mean either half of the question
    if positive and negative:
        turns_said = [positive[0][0], negative[0][0]]
        line = (
            f"Work authorization: the answer in {_turns_phrase(turns_said)} contradicts itself, "
            "confirm on the call"
            if turns_said[0] == turns_said[1]
            else f"Work authorization: answers in {_turns_phrase(turns_said)} disagree, "
            "confirm on the call"
        )
        return WorkAuthReading(verify=[line])
    for items, flag in ((negative, False), (positive, True)):
        if items:
            n, sentence = items[0]
            return WorkAuthReading(flag, _stored(sentence, n), n)
    if weak:
        return WorkAuthReading(
            verify=["Work authorization: confirm whether sponsorship would be needed"]
        )
    if unclear:
        return WorkAuthReading(
            verify=[
                "Work authorization: the answer was unclear, confirm authorization and sponsorship"
            ]
        )
    return WorkAuthReading(verify=["Work authorization: not answered"])
