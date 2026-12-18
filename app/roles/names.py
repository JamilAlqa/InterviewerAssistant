"""Keeping the client's name out of candidate-facing text.

The model is asked to leave the name out, but code is the guarantee: it finds the name however it
is written (case, separators, legal suffixes, possessives, leading words of a longer name) and
replaces it with "the client".
"""

import re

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
    """The distinctive words of a name: legal and generic suffixes dropped from the end."""
    words = re.findall(r"[A-Za-z0-9]+", client_name)
    while len(words) > 1 and words[-1].lower() in SUFFIXES:
        words.pop()
    return words


def _word(w: str, capitalized: bool) -> str:
    if not capitalized:
        return f"(?i:{re.escape(w)})"
    # Leading capital as in a name ("Northwind", "NORTHWIND"), the rest in any case.
    return f"(?-i:{re.escape(w[0].upper())})(?i:{re.escape(w[1:])})"


def _pattern(words: list[str], capitalized: bool) -> re.Pattern[str]:
    body = _SEP.join(_word(w, capitalized) for w in words)
    return re.compile(
        rf"(?<![A-Za-z0-9])(?P<the>(?i:the)\s+)?{body}{_SUFFIX}{_POSSESSIVE}{_END}"
    )


def _patterns(client_name: str) -> tuple[re.Pattern[str], list[re.Pattern[str]]]:
    words = core_words(client_name)
    full = _pattern(words, capitalized=False)
    partial = [_pattern(words[:k], capitalized=True) for k in range(len(words) - 1, 0, -1)]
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
