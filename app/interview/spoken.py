"""Fixed lines, the greeting name, and keeping hidden client names out of what is said aloud."""

import re
from difflib import SequenceMatcher

from app.interview.state import RoleView
from app.roles.names import core_words, join_words

NEUTRAL_QUESTIONS = (
    "What else about your recent work would be good for me to know?",
    "Is there a project you're proud of that we haven't talked about yet?",
    "What would you want more of in your next role?",
)
_LEADS = ("Thanks, I've got that.", "Got it, thank you.", "Thanks for that.")
FALLBACKS = tuple(f"{a} {q}" for a, q in zip(_LEADS, NEUTRAL_QUESTIONS, strict=True))
CLOSE_QUESTION = "Is there anything you'd like to correct or add before we finish?"
FALLBACK_CLOSE = (
    "Thank you, that covers what I wanted to ask. A recruiter will review our whole conversation "
    f"and follow up on next steps. {CLOSE_QUESTION}"
)
# True even when the call failed: the last answer is in the saved transcript.
FALLBACK_GOODBYE = (
    "Thank you, I've added that to the conversation for the recruiter. It was good talking with "
    "you. Goodbye."
)

# One request, such as "Walk me through one model you trained", counts as one question. It opens a
# sentence or is joined to one ("and tell me"); "what did you tell me" is no request.
_REQUEST = re.compile(
    r"(?P<lead>^|[,;:]\s*|\b(?:and|then|or|so|but|now|please|next|okay|ok|thanks)\s+)"
    r"(?:(?:please|just|briefly)\s+)?"
    r"(?:(?:walk|talk|take) me through|tell me|describe|explain|show me|give me|share|"
    r"let me know|help me understand)\b",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"(?<=[.!?])[\"'\u2019\u201d)]*\s+")
_CANNOT_SAY = re.compile(
    r"\b(?:do not|don't|dont|can not|cannot|can't|cant|couldn't|could not) "
    r"(?:(?:really|quite|honestly|clearly|even|actually) )?(?:remember|recall)\b"
    r"|\b(?:don't|dont|do not) (?:really )?know\b"
    r"|\brather not\b|\bnot able to (?:speak|say|point|describe|name|tell|give|go)\b"
    r"|\b(?:can't|cant|cannot|can not|couldn't|could not) (?:really )?"
    r"(?:speak to|say|point to|tell you|give you|name|describe|walk you)\b"
    r"|\b(?:don't|dont|do not) have (?:a|an|any|one|the|much|that) (?:\w+ )?(?:specific|example|"
    r"figure|numbers?|count|details?|more|recollection)\b"
    r"|\ball i can (?:say|tell)\b|\bnothing (?:more|else|specific)\b|\bno recollection\b",
    re.IGNORECASE,
)


def count_questions(text: str) -> int:
    """How many things the reply asks for: question marks, and requests without one."""
    total = 0
    for sentence in _SPLIT.split(text.strip()):
        requests = [m.group("lead").strip() for m in _REQUEST.finditer(sentence)]
        if marks := sentence.count("?"):  # "Tell me, what did you build?" is one
            total += marks + sum(lead.lower() in ("and", "then", "or") for lead in requests)
        else:
            total += len(requests)
    return total


def _asked(line: str) -> list[str]:
    """The questions and requests in a line, as plain lower-case words."""
    parts = _SPLIT.split(line.replace("\u2019", "'"))
    return [" ".join(re.findall(r"[a-z0-9']+", p.lower())) for p in parts if count_questions(p)]


def asked_before(reply: str, earlier: list[str]) -> str | None:
    """The earlier question that the reply asks again in nearly the same words."""
    before = [q for line in earlier for q in _asked(line)]
    for q in _asked(reply):
        for old in before:
            if SequenceMatcher(None, q, old).ratio() >= 0.9:
                return old
    return None


_CLOSING = re.compile(
    r"\b(?:get|got|have) anything wrong\b|\b(?:leave|left) anything out\b"
    r"|\banything (?:you'd like )?to correct\b",
    re.IGNORECASE,
)


def is_closing(reply: str) -> bool:
    """Whether the reply asks the last question of the call, about what was played back."""
    return bool(_CLOSING.search(reply.replace("\u2019", "'")))


def cannot_say_more(answer: str) -> bool:
    return bool(_CANNOT_SAY.search(answer.replace("\u2019", "'")))


_TITLES = {"dr", "mr", "mrs", "ms", "miss", "mx", "prof", "professor", "sir"}
_CREDENTIALS = {
    "phd", "md", "mba", "ms", "msc", "ma", "bs", "bsc", "ba", "mphil", "dphil", "edd", "jd", "esq",
    "pe", "pmp", "cpa", "cfa", "cissp", "rn", "dds", "jr", "sr", "ii", "iii", "iv",
}  # fmt: skip
_NAME = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")
_SENTENCE = re.compile(r"\S.*?(?:[.!?]+[\"'\u2019\u201d)]*(?=\s+[\"'\u201c(]?[A-Z])|$)", re.DOTALL)


def next_neutral(last_line: str | None) -> int:
    """Which neutral line comes next, so the same one is not said twice in a row."""
    for i, question in enumerate(NEUTRAL_QUESTIONS):
        if last_line and last_line.endswith(question):
            return (i + 1) % len(NEUTRAL_QUESTIONS)
    return 0


def first_name(name: str) -> str | None:
    """The name to greet with, or None when it is not clear which word that is."""

    def plain(words: list[str]) -> list[str]:
        return [w for w in words if w.replace(".", "").lower() not in _CREDENTIALS]

    before, *rest = name.split(",")
    after = plain(" ".join(rest).split())
    family = before.split()
    family = family[:1] + plain(family[1:])  # the first word may be initials, as in "JD Smith"
    if after:  # "Smith, Jane"; with more words before the comma it could be anything
        given = after if len(family) == 1 else []
    else:  # "Jane Smith" or "Jane Smith, PhD"; "Smith, PhD" may be a family name
        given = family if not rest or len(family) > 1 else []
    if given and given[0].rstrip(".").lower() in _TITLES:
        given = given[1:]
        if len(given) < 2 and not after:  # "Dr. Lee" is a family name
            return None
    if not given or not _NAME.fullmatch(given[0]) or len(given[0]) == 1:
        return None
    return given[0].title() if name.isupper() or name.islower() else given[0]


def _hidden_name(client_name: str) -> re.Pattern[str] | None:
    """The whole core name in any case, or its first two words as a name. Never one leading word.

    A one-word name matches with a capital or as stored, so "a stripe" is not "Stripe" and "eBay"
    is found.
    """
    words = core_words(client_name)
    if not words:
        return None
    real = [i for i, w in enumerate(words) if w != "and"]
    first_two = words[: real[:2][-1] + 1]
    options = [
        join_words(first_two, lambda w: f"{re.escape(w[0].upper())}(?i:{re.escape(w[1:])})"),
        join_words(first_two, re.escape),
    ]
    if len(words) > 1:
        options.append(f"(?i:{join_words(words, re.escape)})")
    return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(options)})(?![a-z0-9])")


def drop_hidden(reply: str, roles: list[RoleView]) -> str:
    """The reply without any sentence that names a hidden client.

    Sentences are dropped, never edited: a substitute for the name would confirm a guess.
    """
    spans = [
        m.span()
        for r in roles
        if r.client_name and not r.is_public and (p := _hidden_name(r.client_name))
        for m in p.finditer(reply)
    ]
    if not spans:
        return reply
    kept = [
        s.group().strip()
        for s in _SENTENCE.finditer(reply)
        if not any(a < s.end() and b > s.start() for a, b in spans)
    ]
    return " ".join(kept)
