"""Fixed lines, the greeting name, and keeping hidden client names out of what is said aloud."""

import re
from collections.abc import Callable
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
    "Thank you, I've added that to the conversation for the recruiter, who will follow up on next "
    "steps. It was good talking with you. Goodbye."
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


_GENERAL = frozenset(
    "the and for you your are was were have has had did does can could would what which when where "
    "who how why that this with from one ever next role work tell about there into "
    "looking hoping aiming want".split()
)


def _same_question(a: str, b: str) -> bool:
    """Nearly the same words, or the same content words in another order. "What are you looking for"
    and "what pay are you hoping for" look alike but share nothing that matters."""
    ratio = SequenceMatcher(None, a, b).ratio()
    x, y = ({w for w in q.split() if len(w) > 2 and w not in _GENERAL} for q in (a, b))
    shared, least = len(x & y), min(len(x), len(y))
    return (ratio >= 0.9 and (shared > 0 or a == b)) or (
        least >= 4 and shared >= 0.8 * least and (ratio >= 0.7 or shared >= 5)
    )


def asked_before(reply: str, earlier: list[str]) -> str | None:
    """The earlier question that the reply asks again in nearly the same words."""
    before = [q for line in earlier for q in _asked(line)]
    for q in _asked(reply):
        for old in before:
            if _same_question(q, old):
                return old
    return None


_CLOSING = re.compile(
    r"\b(?:get|got|have) anything wrong\b|\b(?:leave|left) anything out\b"
    r"|\banything (?:you'd like )?to correct\b",
    re.IGNORECASE,
)


_JOIN = re.compile(
    r",?\s+and\s+(?=(?:how|what|who|which|when|why|where|did|do|does|have|has|are|is|was|were|would|"
    r"could|can)\b)",
    re.IGNORECASE,
)
# The second half points back at the first: "how did you plan it", "what was your part".
_POINTS_BACK = re.compile(
    r"\b(?:it|its|that|this|they|them|their|those|these|there|ones?|your (?:own )?(?:part|role)|"
    r"if so|first|then|cause|result|outcome|reason)\b",
    re.IGNORECASE,
)
_COMMON = {"what", "which", "when", "where", "have", "your", "with", "about", "were", "would",
           "could", "does", "from", "next", "role", "work", "want", "current", "used"}  # fmt: skip


def joins_two_things(reply: str) -> bool:
    """Whether one question asks for two different things. A second half about the same thing
    passes, and so does the work authorization question."""
    for part in _SPLIT.split(reply.replace("\u2019", "'")):
        m = _JOIN.search(part)
        if not m or not count_questions(part) or re.search(r"\bsponsor", part, re.IGNORECASE):
            continue
        first, second = part[: m.start()], part[m.end() :]
        short = len(second.split()) <= 3  # "and what changed", "and what you did"
        same = content_words(first) & content_words(second)
        if not short and not _POINTS_BACK.search(second) and not same:
            return True
    return False


_QUESTION_WORD = r"(?:what|how|why|who|which|when|where)\b"
_SECOND_HALF = re.compile(
    rf",?\s+and\s+(?:then\s+)?(?:(?P<word>{_QUESTION_WORD})|(?:did|do|does|is|are|was|were|has|"
    r"have|can|could|would|will) (?:you|it|they|he|she|that|this|those|people|anyone|anybody)\b)",
    re.IGNORECASE,
)


def has_second_half(reply: str) -> bool:
    """The strict rule, for a question about their own work: a second question after "and" counts
    whatever it is about, with a comma or without. "You and your team" is no second question, nor is
    the second of a pair, as in "how do you decide what goes in and what stays out"."""
    for part in _SPLIT.split(reply.replace("\u2019", "'")):
        for m in _SECOND_HALF.finditer(part) if count_questions(part) else ():
            first = part[: m.start()]
            inner = re.findall(rf"\b{_QUESTION_WORD}", first.lower())[1:]
            pair = m["word"] and m["word"].lower() in inner
            if len(first.split()) > 2 and not pair:  # "Okay, and who is it for?" is one
                return True
    return False


_WANTS_ROLES = re.compile(
    r"\b(?:hear|hearing|know|learn|tell me|say|understand)\b[^.?!]{0,25}\b(?:about|what)\b"
    r"[^.?!]{0,20}"
    r"\b(?:the (?:role|job|position|opening|team)s?\b(?! of)|(?:you(?:'re| are) hiring|you have|"
    r"you've got|is open)\b)"
    r"|\bhear(?:ing)? what you (?:have|'ve got)\b|\bwhat you have (?:in mind|open|available)\b"
    r"|\b(?:what|which) (?:kinds? of |sorts? of )?(?:roles|positions|jobs|openings)\b[^.!]*\?"
    r"|\bwhat(?:'s| is| does) (?:the|this) (?:role|job|position)\b",
    re.IGNORECASE,
)


def asks_about_roles(answer: str) -> bool:
    """Whether the candidate asks what the roles are, or says they would like to hear it."""
    return bool(_WANTS_ROLES.search(answer.replace("\u2019", "'")))


def explains_roles(reply: str) -> bool:
    return bool(re.search(r"\b(?:roles|openings|positions)\b", reply, re.IGNORECASE))


_GOODBYE = frozenset(
    "thank thanks you your for time today a an the recruiter recruiters will review reviews "
    "reviewing our this that that's whole conversation everything and follow follows up on with "
    "next steps be in touch have good great nice lovely wonderful rest of day week weekend evening "
    "afternoon morning goodbye bye take care it it's was is were talking speaking chatting to all "
    "i i've i'll noted appreciate appreciated soon from hear you'll so very much again here now "
    "helpful clear pleasure enjoy best luck they they'll about who us call then well".split()
)


def plain_goodbye(text: str, name: str) -> bool:
    """Whether it only thanks them, says what happens next and uses their name. Anything else, such
    as a list of what they have not done, has words that do not belong here."""
    names = set(re.findall(r"[^\W\d_]+", name.lower()))
    words = re.findall(r"[^\W_]+(?:'[^\W_]+)?", text.lower().replace("\u2019", "'"))
    known = bool(words) and all(w in _GOODBYE or w in names for w in words)
    return known and not any(map(_promises, sentences(text.replace("\u2019", "'"))))


# A recruiter reviews and follows up: that is all that happens next for certain.
_PROMISE = re.compile(
    r"\byou(?:'ll| will| were| are| have| has)\b|\b(?:we|i|they)(?:'ll| will)\b"
    r"|\bwill (?!(?:now |also )?(?:review|follow)\b)|\bcall you\b|\bhear\b",
    re.IGNORECASE,
)
_NEXT = re.compile(r"\b(?:recruiters?|follows?|touch)\b", re.IGNORECASE)
_WHEN = re.compile(
    r"\b(?:today|soon|now|week|weekend|day|evening|afternoon|morning|then)\b", re.IGNORECASE
)


def _promises(sentence: str) -> bool:
    """Whether a sentence of the goodbye says how it will go for them, or when."""
    rest = re.sub(r"\byour time today\b", " ", sentence, flags=re.IGNORECASE)
    return bool(_PROMISE.search(rest) or (_NEXT.search(rest) and _WHEN.search(rest)))


def content_words(text: str) -> set[str]:
    """The first letters of the words that carry meaning, for a rough comparison."""
    return {w[:5] for w in re.findall(r"[a-z0-9]{4,}", text.lower()) if w not in _COMMON}


def is_closing(reply: str) -> bool:
    """Whether the reply asks the last question of the call, about what was played back."""
    return bool(_CLOSING.search(reply.replace("\u2019", "'")))


# "I can't name the client" holds back a name, not the work.
_HOLDS_BACK_A_NAME = re.compile(
    r"\b(?:can't|cant|cannot|can not|not able to|rather not|couldn't) (?:really )?"
    r"(?:name|say|tell you|give you|mention|share|disclose) (?:who |which |the name of )*"
    r"(?:the|our|my|that|their|any) (?:\w+ )?(?:client|customer|company|employer|vendor|name)s?\b",
    re.IGNORECASE,
)
_STILL_ANSWERS = re.compile(r"\b(?:but|though|although|however|except)\b,?\s+([^.!?]+)", re.I)
_NO_ANSWER = re.compile(
    r"\bguess|\bnot sure\b|\bunsure\b|\bmake (?:it|one|something) up\b|\b(?:can|could|will) "
    r"(?:look|check|find|send)\b",
    re.IGNORECASE,
)


def cannot_say_more(answer: str) -> bool:
    """Whether the candidate has no more to say on it. "I don't have the exact number, but about
    three hundred million rows" is an answer."""
    text = _HOLDS_BACK_A_NAME.sub(" ", answer.replace("\u2019", "'"))
    found = list(_CANNOT_SAY.finditer(text))
    if not found:
        return False
    after = _STILL_ANSWERS.search(text, found[-1].end())
    given = after.group(1) if after else ""
    return len(given.split()) < 3 or bool(_NO_ANSWER.search(given))


_TITLES = {"dr", "mr", "mrs", "ms", "miss", "mx", "prof", "professor", "sir"}
_CREDENTIALS = {
    "phd", "md", "mba", "ms", "msc", "ma", "bs", "bsc", "ba", "mphil", "dphil", "edd", "jd", "esq",
    "pe", "pmp", "cpa", "cfa", "cissp", "rn", "dds", "jr", "sr", "ii", "iii", "iv",
}  # fmt: skip
_NAME = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")
_SENTENCE = re.compile(r"\S.*?(?:[.!?]+[\"'\u2019\u201d)]*(?=\s+[\"'\u201c(]?[A-Z])|$)", re.DOTALL)


def sentences(text: str) -> list[str]:
    return [m.group().strip() for m in _SENTENCE.finditer(text)]


def drop_sentences(text: str, bad: Callable[[str], bool]) -> str:
    """The text without the sentences that `bad` finds; "" if what is left is still bad."""
    kept = " ".join(s for s in sentences(text) if not bad(s))
    return "" if bad(kept) else kept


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
