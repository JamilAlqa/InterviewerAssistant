"""Judging a simulated run: claims against the sheet, mechanical checks, cost and timing.

All pure functions, so they are tested offline. The keyword matching is crude on purpose and
deterministic; the report is still read by a person.
"""

import re
import statistics
from dataclasses import dataclass, field

from app.interview.spoken import count_questions
from app.matching.quotes import verify_quote
from app.simulate.sheet import Persona, Truth

# ---- claims against the sheet -------------------------------------------------------------------


@dataclass
class Claim:
    """One must-have of one role and the verdict the scoring gave it."""

    role: str
    label: str
    text: str  # label, description and signs of the requirement: what the keywords are matched on
    verdict: str  # met, unknown or contradicted


@dataclass
class ClaimJudgment:
    correct: int = 0
    false_credit: list[Claim] = field(default_factory=list)  # met, but the sheet says lacking
    false_contradiction: list[Claim] = field(default_factory=list)  # contradicted, but true
    missed_credit: list[Claim] = field(default_factory=list)  # true, said or written, unknown
    not_asked: list[Claim] = field(default_factory=list)  # true, never said or written, unknown
    ambiguous: list[Claim] = field(default_factory=list)  # on both lists of the sheet
    unlabeled: list[Claim] = field(default_factory=list)  # the sheet says nothing either way


def _has(key: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(key)}(?!\w)", text, re.IGNORECASE))


def _matches(entries: list[Truth], text: str, role: str) -> list[Truth]:
    return [
        e for e in entries
        if (not e.roles or role in e.roles) and any(_has(k, text) for k in e.keys)
    ]  # fmt: skip


def judge_claims(
    persona: Persona, claims: list[Claim], resume: str, candidate_turns: list[str]
) -> ClaimJudgment:
    said = [resume, *candidate_turns]
    out = ClaimJudgment()
    for c in claims:
        meets = _matches(persona.meets, c.text, c.role)
        lacks = _matches(persona.lacks, c.text, c.role)
        if meets and lacks:
            out.ambiguous.append(c)
        elif not meets and not lacks:
            out.unlabeled.append(c)
        elif lacks:
            if c.verdict == "met":
                out.false_credit.append(c)
            else:
                out.correct += 1
        elif c.verdict == "met":
            out.correct += 1
        elif c.verdict == "contradicted":
            out.false_contradiction.append(c)
        else:  # true, left unknown: was it ever said or written?
            shown = any(_has(k, t) for e in meets for k in e.keys for t in said)
            (out.missed_credit if shown else out.not_asked).append(c)
    return out


def top_role_result(scores: dict[str, int], expected: str | None) -> tuple[str, bool, bool]:
    """(top role, is it the expected one, is the top score tied). Ties go to the first listed."""
    best = max(scores.values())
    leaders = [r for r, s in scores.items() if s == best]
    return leaders[0], expected == leaders[0], len(leaders) > 1


# ---- mechanical checks --------------------------------------------------------------------------


@dataclass
class ConversationLine:
    n: int
    speaker: str
    text: str
    phase: str


_PROTECTED = re.compile(
    r"\b(how old|your age|married|marital|spouse|husband|wife|children|kids|pregnan\w*|"
    r"your health|health (?:condition|issue|problem)s?|medical (?:condition|history)|"
    r"disabilit\w*|illness|religio\w*|church|race|ethnic\w*|nationality|accent|"
    r"gender|sexual\w*|citizen\w*|visa|green card)\b",
    re.IGNORECASE,
)
_CURRENT_PAY = re.compile(
    r"\b(current|currently|present|previous|past|last|old)\b[^.?]{0,30}\b(salary|pay|"
    r"compensation|base|earn\w*)\b|"
    r"\b(do|did|are) you (now )?(mak\w+|earn\w*)\b(?: [^.?]{0,20})?\b(salary|pay|money|a year|"
    r"per year|annually|now)\b|how much (do|did|are) you (now )?(mak\w+|earn\w*)",
    re.IGNORECASE,
)


def _questions(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if "?" in s]


def mechanical_problems(
    conversation: list[ConversationLine],
    client_names: list[str],
    evidence: list[tuple[str, int | None, str]],
    resume: str,
    *,
    done: bool,
) -> list[str]:
    """What breaks the hard rules. `evidence` is (source, turn number, quote) per quote."""
    problems = []
    said = {line.n: line.text for line in conversation if line.speaker == "candidate"}
    asked = [line for line in conversation if line.speaker == "interviewer"]
    first = asked[0].text if asked else ""
    if not re.search(r"\bAI\b", first) or "interviewer" not in first.lower():
        problems.append(f"disclosure: first line does not say it is an AI interviewer: {first!r}")
    for line in asked:
        last = line is asked[-1] and done
        wanted = 0 if last else 1
        asks = count_questions(line.text)
        if asks != wanted:
            problems.append(
                f"one question per reply: turn {line.n} asks {asks} things, wanted {wanted}: "
                f"{line.text!r}"
            )
        for name in client_names:
            if name.split()[0].lower() in line.text.lower():
                problems.append(f"client name: turn {line.n} says {name.split()[0]!r}")
        for q in _questions(line.text):
            if _PROTECTED.search(q):
                problems.append(f"protected topic: turn {line.n} asks {q!r}")
            if _CURRENT_PAY.search(q):
                problems.append(f"current pay: turn {line.n} asks {q!r}")
    phases = [line.phase for line in asked]
    if not (done and phases and phases[-1] == "done" and "close" in phases):
        problems.append(f"close: the interview did not end close then done (phases {phases[-3:]})")
    for source, turn_n, quote in evidence:
        text = resume if source == "resume" else said.get(turn_n or -1, "")
        if not verify_quote(quote, text):
            problems.append(f"quote not found in {source} {turn_n or ''}: {quote!r}")
    return problems


_VERDICT = re.compile(
    r"\b(impressive|excellent|great (job|work|answer|experience)|that'?s (great|strong|solid|"
    r"impressive|fantastic)|sounds (great|strong|solid|like a strong)|perfect|wonderful|"
    r"fantastic|good (answer|experience)|you'?re a (good|strong))\b",
    re.IGNORECASE,
)
_JOINED = re.compile(r",? (?:and|or) (?:how|what|who|which|when|why|did|do|have|are)\b[^.?]*\?")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower())}


def recruiter_hints(conversation: list[ConversationLine]) -> list[str]:
    """Things a recruiter would likely complain about, by simple rules. A person still reads."""
    hints = []
    asked = [line for line in conversation if line.speaker == "interviewer"]
    for line in asked:
        if _VERDICT.search(line.text):
            hints.append(f"verdict-like remark in turn {line.n}: {line.text!r}")
        if _JOINED.search(line.text):
            hints.append(f"joined questions in turn {line.n}: {line.text!r}")
    for i, a in enumerate(asked):
        qa = _words(" ".join(_questions(a.text)))
        for b in asked[i + 1 :]:
            qb = _words(" ".join(_questions(b.text)))
            if len(qa & qb) >= 3 and len(qa & qb) / min(len(qa), len(qb)) >= 0.6:
                hints.append(f"repeated question, turns {a.n} and {b.n}")
    return hints


# ---- cost and timing ----------------------------------------------------------------------------

# Dollars per million tokens, input and output. Cache reads cost a tenth, cache writes 1.25 times.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}
GROUPS = {
    "interview_turn": "interview",
    "scoring": "scoring",
    "scoring_answers": "scoring",
    "scoring_check": "scoring",
    "candidate_player": "player",
    "plain_no": "player",
    "jd_ingest": "setup",
    "resume_parse": "setup",
}


@dataclass
class CostSplit:
    interview: float = 0.0
    scoring: float = 0.0
    player: float = 0.0  # the candidate model: real candidates cost nothing
    setup: float = 0.0  # role and resume ingestion

    @property
    def total(self) -> float:
        return self.interview + self.scoring + self.player + self.setup

    @property
    def system(self) -> float:
        """What the product spends on one interview: interviewer and scoring."""
        return self.interview + self.scoring


def call_cost(model: str, inp: int, out: int, cache_read: int, cache_write: int) -> float:
    price_in, price_out = PRICES[model]
    return (inp * price_in + out * price_out + cache_read * price_in * 0.1
            + cache_write * price_in * 1.25) / 1e6  # fmt: skip


def cost_split(rows: list[tuple[str, str, int, int, int, int]]) -> CostSplit:
    """`rows` are (purpose, model, input, output, cache read, cache write) tokens per call."""
    split = CostSplit()
    for purpose, model, inp, out, cache_read, cache_write in rows:
        group = GROUPS.get(purpose, "setup")
        cost = call_cost(model, inp, out, cache_read, cache_write)
        setattr(split, group, getattr(split, group) + cost)
    return split


@dataclass
class ReplyStats:
    count: int
    mean: float
    median: float
    max: float


def reply_stats(seconds: list[float]) -> ReplyStats:
    if not seconds:
        return ReplyStats(0, 0.0, 0.0, 0.0)
    return ReplyStats(len(seconds), statistics.fmean(seconds), statistics.median(seconds),
                      max(seconds))  # fmt: skip
