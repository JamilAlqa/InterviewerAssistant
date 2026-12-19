"""Keeping the client's name out of candidate-facing text.

The model is asked to leave the name out, but code is the guarantee: it finds the name however it
is written (case, separators, legal suffixes, possessives, leading words of a longer name) and
replaces it with "the client".
"""

import re
from collections.abc import Callable

PLACEHOLDER = "the client"
SUFFIXES = (
    "incorporated", "corporation", "holdings", "company", "limited", "group", "corp", "inc",
    "llc", "llp", "ltd", "plc", "gmbh", "co", "lp", "ag", "sa",
)  # fmt: skip
_SEP = r"[^A-Za-z0-9]{0,3}"
_END = r"(?-i:(?![a-z0-9]))"  # not followed by a lowercase letter or digit
_SUFFIX = (
    rf"(?:{_SEP}(?i:{'|'.join(SUFFIXES)}){_END}(?:\.(?=\s+[a-z]|,))?)*"  # "Inc." inside a sentence
)
_POSSESSIVE = r"(?P<poss>['\u2019]s)?"


def core_words(client_name: str) -> list[str]:
    """The distinctive words of a name, without a leading "The" or legal and generic suffixes.

    "&" and "and" both come back as "and".
    """
    words = re.findall(r"[A-Za-z0-9]+|&", client_name)
    words = ["and" if w == "&" or w.lower() == "and" else w for w in words]
    while len(words) > 1 and words[0].lower() in ("the", "and"):
        words.pop(0)
    while len(words) > 1 and words[-1].lower() in (*SUFFIXES, "and"):
        words.pop()
    return words if words != ["and"] else []


def join_words(words: list[str], render: Callable[[str], str]) -> str:
    """A pattern for the words in a row, however they are separated. "and" may be "&" or missing,
    and the initials of "JP Morgan" may be written "J.P."."""

    def one(w: str) -> str:
        initials = len(words) > 1 and w.isalpha() and w.isupper() and len(w) in (2, 3)
        return _SEP.join(render(ch) for ch in w) if initials else render(w)

    out = ""
    for i, w in enumerate(words):
        if w == "and":
            out += rf"(?:(?i:and|&){_SEP})?"
        else:
            out += one(w) + (_SEP if i < len(words) - 1 else "")
    return out


def _word(w: str, capitalized: bool) -> str:
    if not capitalized:
        return f"(?i:{re.escape(w)})"
    # Leading capital as in a name ("Northwind", "NORTHWIND"), the rest in any case.
    return f"(?-i:{re.escape(w[0].upper())})(?i:{re.escape(w[1:])})"


def _pattern(words: list[str], capitalized: bool) -> re.Pattern[str]:
    body = join_words(words, lambda w: _word(w, capitalized))
    return re.compile(
        rf"(?<![A-Za-z0-9])(?P<the>(?i:the)\s+)?{body}{_SUFFIX}{_POSSESSIVE}{_END}"
    )


def _patterns(client_name: str) -> tuple[re.Pattern[str], list[re.Pattern[str]]]:
    words = core_words(client_name)
    full = _pattern(words, capitalized=False)
    partial = [
        _pattern(words[:k], capitalized=True)
        for k in range(len(words) - 1, 0, -1)
        if words[k - 1] != "and"
    ]
    return full, partial


def _replace(pattern: re.Pattern[str], text: str) -> str:
    def sub(m: re.Match[str]) -> str:
        before = text[: m.start()].rstrip()
        capital = (m.group("the") or "")[:1] == "T" or not before or before[-1] in ".!?\n"
        out = PLACEHOLDER[0].upper() + PLACEHOLDER[1:] if capital else PLACEHOLDER
        return out + ("'s" if m.group("poss") else "")

    return pattern.sub(sub, text)


def names_client(text: str, client_name: str) -> bool:
    """True if the text still names the client, whole or by its leading words."""
    full, partial = _patterns(client_name)
    return any(p.search(text) for p in (full, *partial))


def scrub_client_name(text: str, client_name: str) -> str:
    if not client_name.strip() or not core_words(client_name):
        return text
    full, partial = _patterns(client_name)
    for pattern in (full, *partial):
        text = _replace(pattern, text)
    return text


def drop_client_keywords(keywords: list[str], client_name: str | None) -> list[str]:
    """The recognition keywords without those that hold the first distinctive word of the client's
    name, in any case.

    Dropped, not replaced: "the client claims" helps nobody recognize a skill. A word of five
    letters or more counts anywhere in the keyword ("halcyonmutual.com"), a shorter one only as a
    word of its own ("arc", not "search"). A short first word or initials also count together with
    the word after them ("jpmorgan" for J.P. Morgan Chase). Losing a keyword costs little, naming
    the client a lot.
    """
    words = core_words(client_name or "")
    if not words:
        return keywords
    lead = words[:1]
    if len(words[0]) < 5:  # with any more initials and the word after them
        rest = [i for i, w in enumerate(words) if i > 0 and w != "and"]
        n = next((i for i in rest if len(words[i]) > 1), rest[-1] if rest else 0)
        lead = words[: n + 1]

    def found(part: list[str]) -> str:
        body = join_words(part, re.escape)
        long = sum(len(w) for w in part if w != "and") >= 5
        return body if long else rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])"

    pattern = re.compile(f"{found(words[:1])}|{found(lead)}", re.IGNORECASE)
    return [k for k in keywords if not pattern.search(k)]
