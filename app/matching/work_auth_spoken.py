"""Work authorization as the candidate said it in the interview. Pure functions.

A wrong flag is worse than none, so a flag is set only for a short list of clear, first-person,
present-tense statements, read from the whole answer (not from pieces split at "and" and "but"):

  yes: "I'm a US citizen", "I have a green card", "I'm a permanent resident", "I don't need
       sponsorship", "authorized to work here without sponsorship"
  no:  "I need sponsorship", "I'm not authorized to work in the US", "I'm on an H-1B" (or OPT,
       F-1, TN, L-1 ...), "I don't have work authorization"

Everything else is unknown with a line that names the answer to look at: hedges ("I don't think
I'll need"), time limits ("for now", "until my OPT runs out"), past or pending status ("I had",
"my green card is pending"), other people's status, "can't work without sponsorship", corrections,
a bare "yes" or "no", and statements that disagree with each other.

Sponsorship wording counts only in the answer to the authorization question, or in an explicit
first-person statement elsewhere ("the project had no sponsorship from leadership" means nothing).
Only the candidate's own turns count. The result is a flag for the recruiter, never part of a score.
"""

import re
from dataclasses import dataclass, field

from app.interview.protected import mentions_protected
from app.matching.quotes import is_bare_answer

_QUESTION = re.compile(
    r"authori[sz]ed to work|work authori[sz]ation|sponsorship|legally (?:able|allowed)", re.I
)
_TOPIC = re.compile(
    r"authori[sz]|sponsor|visa|citizen|green card|permanent resident|work in the us|h-?1b|"
    r"\bopt\b|\bcpt\b|f-?1\b",
)
# Words that give the answer away even when the sentence is only about the answer's reason.
_PRIVATE = re.compile(
    r"citizen|green\s?card|visa|h-?1b|h-?4|\bopt\b|\bcpt\b|\bead\b|f-?1|permanent resident|"
    r"naturali[sz]ed",
    re.I,
)

_CONTRACTIONS = [
    (r"\bcan't\b", "cannot"), (r"\bwon't\b", "will not"), (r"\bshan't\b", "shall not"),
    (r"n't\b", " not"), (r"\bi'm\b", "i am"), (r"'ve\b", " have"), (r"'ll\b", " will"),
    (r"'d\b", " would"), (r"'re\b", " are"), (r"\bit's\b", "it is"), (r"\bthat's\b", "that is"),
]  # fmt: skip
# Anything here makes the whole answer unclear.
_UNCLEAR = re.compile(
    r"\bi think\b|\bi guess\b|\bi believe\b|\bi suppose\b|\bi assume\b|\bi hope\b|\bmaybe\b|"
    r"\bprobably\b|\bperhaps\b|\bnot sure\b|\bunsure\b|\bmight\b|\bdepends?\b|\bhopefully\b|"
    r"\bdo not think\b|\bdo not know\b|\bno idea\b|\bshould be\b|\bsupposedly\b|\bif\b|"
    r"\bunless\b|"  # hedges
    r"\bfor now\b|\bnot now\b|\buntil\b|\blater\b|\beventually\b|\bin the future\b|"
    r"\bexpires?\b|\bruns? out\b|\bsoon\b|\bafter\b|\btemporar\w+|\bfor the next\b|"  # time limits
    r"\bhad\b|\bused to\b|\bwas\b|\bwere\b|\bpending\b|\bapplied\b|\bapplying\b|\bwaiting\b|"
    r"\bin process\b|\bexpired\b|\bpreviously\b|\bwill get\b|\bgoing to get\b|"  # past, pending
    r"\bmy (?:wife|husband|spouse|partner|parents?|mother|father|friend|boss|girlfriend|"
    r"boyfriend|brother|sister|fiancee?)\b|"
    r"\b(?:he|she|they) (?:is|are|has|have|needs?)\b|"  # others
    r"\bcannot\b[^.]*\bwork\b|"  # "cannot work without sponsorship"
    r"\bsorry\b|\bmisspoke\b|\bactually\b|\bi meant\b|\bi mean\b|\bscratch that\b|"
    r"\btake that back\b|\bcorrection\b|\bwait\b|\bmy bad\b|\boops\b|\bother way around\b"  # fixes
)
_CORRECTION = re.compile(
    r"\bsorry\b|\bmisspoke\b|\bi meant\b|\bscratch that\b|\btake that back\b|\bcorrection\b|"
    r"\bmy bad\b|\bi said\b"
)
_STATUS = r"(?:h-?1b|h-?4|opt|cpt|f-?1|tn|l-?1|e-?3|o-?1|j-?1|ead)"
# Clear statements, in first person. The second item says whether it is only meant in an answer.
_YES = [
    (re.compile(r"\bi am (?:a |an )?(?:naturali[sz]ed |legal |us )?"
                r"(?:(?:us|american|united states) )?citizen\b(?! of)"), False),
    (re.compile(r"\bi am (?:a |an )?(?:lawful |legal )?(?:permanent resident|green card holder)\b"),
     False),
    (re.compile(r"\bi (?:have|hold) (?:a |my )?(?:valid )?green card\b"), False),
    (re.compile(r"\b(?:i|we) (?:do not|would not|will not|would never|will never|never|do not "
                r"ever) (?:need|require)s? (?:any )?(?:visa )?sponsorship\b"), False),
    (re.compile(r"\bi (?:do not|would not|will not) have to (?:get|be) sponsored\b"), False),
    (re.compile(r"\bwithout (?:any |needing )?(?:visa )?sponsorship\b|\bno (?:need for )?"
                r"(?:visa )?sponsorship\b"), True),
]  # fmt: skip
_NO = [
    (re.compile(r"\bi am not (?:\w+ ){0,2}(?:authori[sz]ed|eligible|allowed|permitted|able) to "
                r"work\b"), False),
    (re.compile(r"\bi do not have (?:any |a )?(?:us )?work authori[sz]ation\b"), False),
    (re.compile(rf"\bi am (?:currently |now )?on (?:a |an |my )?(?:{_STATUS}|student visa|"
                rf"work visa|temporary visa)\b"), False),
    (re.compile(r"\b(?:i|we) (?:will |would |still |am going to |do |did )?(?:need|require)s? "
                r"(?:visa )?sponsorship\b"), False),
]  # fmt: skip
_AUTHORIZED = re.compile(r"\bauthori[sz]ed\b|(?:eligible|allowed|permitted|able) to work\b")
_AGREEING = ("yes", "yeah", "yep", "yup", "sure", "i")

YES_KIND, NO_KIND, WEAK, UNCLEAR = "yes", "no", "weak", "unclear"


@dataclass
class WorkAuthReading:
    authorized: bool | None = None  # True: can work without sponsorship; False: cannot
    evidence: str | None = None  # the sentence, or "Stated in answer N" when it names a visa
    turn_n: int | None = None
    reached: bool = False  # the topic came up; if False, nothing earlier should be touched
    verify: list[str] = field(default_factory=list)


def _norm(text: str) -> str:
    t = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    t = re.sub(r"\bu\.\s?s\.?(?=\W|$)", "us", t)
    for pattern, repl in _CONTRACTIONS:
        t = re.sub(pattern, repl, t)
    return re.sub(r"\s+", " ", t).strip()


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _matches(norm: str, patterns, in_answer: bool) -> bool:
    return any((in_answer or not answer_only) and p.search(norm) for p, answer_only in patterns)


def _judge(text: str, in_answer: bool, asked: str) -> str | None:
    """What one turn says, or None if it says nothing about the topic. The whole turn is read."""
    if not in_answer:  # outside the answer, only the clauses that make the statement count
        clauses = re.split(r"[,;.!?]|\b(?:so|but)\b", text, flags=re.I)
        text = " ".join(c for c in clauses if _matches(_norm(c), _YES + _NO, False))
    norm = _norm(text)
    yes = _matches(norm, _YES, in_answer)
    no = _matches(norm, _NO, in_answer)
    flagged = _UNCLEAR.search(norm) is not None
    if not in_answer:
        if not (yes or no):
            return None
        return UNCLEAR if flagged or (yes and no) else (YES_KIND if yes else NO_KIND)
    if flagged or (yes and no):
        return UNCLEAR
    if yes:
        return YES_KIND
    if no:
        return NO_KIND
    if is_bare_answer(text):
        words = re.findall(r"[\w']+", text.lower())
        if words and words[0] in _AGREEING:
            return WEAK if "authori" in asked.lower() else UNCLEAR
        return UNCLEAR
    if _AUTHORIZED.search(norm) and not re.search(r"\bnot\b|\bno\b", norm):
        return WEAK
    return UNCLEAR if _TOPIC.search(norm) else None


def _stored(sentence: str, turn_n: int) -> str:
    """The sentence, unless it names citizenship or a visa: then only where it was said."""
    if mentions_protected(sentence) or _PRIVATE.search(sentence):
        return f"Stated in answer {turn_n}"
    return sentence.strip()


def _evidence(text: str, kind: str, turn_n: int) -> str:
    patterns = _YES if kind == YES_KIND else _NO
    for sentence in _sentences(text):
        if _matches(_norm(sentence), patterns, True):
            return _stored(sentence, turn_n)
    return _stored(text, turn_n)


def _two(turns: list[int]) -> str:
    turns = sorted(set(turns))
    return f"turn {turns[0]}" if len(turns) == 1 else f"turns {turns[0]} and {turns[1]}"


def read_work_auth(turns: list[tuple[int, str, str]]) -> WorkAuthReading:
    """Read the candidate's statements. `turns` are (n, speaker, text) in order."""
    results: list[tuple[int, str, str]] = []  # turn, kind, text
    for idx, (n, speaker, text) in enumerate(turns):
        if speaker != "candidate":
            continue
        asked = turns[idx - 1][2] if idx and turns[idx - 1][1] == "interviewer" else ""
        in_answer = bool(_QUESTION.search(asked))
        kind = _judge(text, in_answer, asked)
        if kind is None and in_answer and _UNCLEAR.search(_norm(text)):
            kind = UNCLEAR  # a hedge or a dodge about the question still counts as an answer
        if kind is not None:
            results.append((n, kind, text))
    # A correction right after a clear answer takes it back.
    for n, kind, _ in results:
        if kind in (YES_KIND, NO_KIND):
            after = next(((m, t) for m, s, t in turns if s == "candidate" and m > n), None)
            if after and _CORRECTION.search(_norm(after[1])) and not any(
                r[0] == after[0] for r in results
            ):
                results.append((after[0], UNCLEAR, after[1]))
            break
    results.sort(key=lambda r: r[0])
    if not results:
        return WorkAuthReading(verify=["Work authorization: not answered"])
    kinds = {k for _, k, _ in results}
    clear = kinds & {YES_KIND, NO_KIND}
    if len(clear) == 2 or (clear and UNCLEAR in kinds):
        picked = [results[0][0], next(n for n, k, _ in results[1:] if k != results[0][1])]
        if results[0][1] == results[-1][1]:
            picked = [results[0][0], next(n for n, k, _ in results if k == UNCLEAR)]
        line = f"Work authorization: answers in {_two(picked)} disagree, confirm on the call"
        return WorkAuthReading(reached=True, verify=[line])
    if clear:
        kind = next(iter(clear))
        n, _, text = next(r for r in results if r[1] == kind)
        return WorkAuthReading(kind == YES_KIND, _evidence(text, kind, n), n, reached=True)
    n = results[0][0]
    if kinds == {WEAK}:
        line = (
            "Work authorization: confirm whether sponsorship would be needed "
            f"(answer in turn {n})"
        )
    else:
        n = next(r[0] for r in results if r[1] == UNCLEAR)
        line = (
            f"Work authorization: the answer in turn {n} was unclear, "
            "confirm authorization and sponsorship"
        )
    return WorkAuthReading(reached=True, verify=[line])
