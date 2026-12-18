"""Checking that a quote really is in the text it is said to come from. Pure functions.

No fuzzy matching: the quote must appear as written, apart from case, runs of whitespace, curly
versus straight quotes, kinds of dash, and punctuation at either end. It must start and end on word
boundaries, and "..." is not a join: a quote with an ellipsis only matches text that has one.
"""

import re
import unicodedata

_QUOTES = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u201c": '"', "\u201d": '"',
     "\u201e": '"', "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
     "\u2015": "-", "\u2212": "-", "\u00a0": " "}
)  # fmt: skip
_EDGE = " \t\r\n.,;:!?\"'()[]-"

# Answers that carry no evidence on their own: they only mean something next to the question.
BARE_WORDS = frozenset(
    "yes yeah yep yup yea sure no nope nah ok okay correct right absolutely definitely certainly "
    "indeed exactly of course i am do did mhm uh huh mm hmm please thanks thank you".split()
)


def normalize(text: str) -> str:
    """Lower case, straight quotes and dashes, one space between words."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _core(quote: str) -> str:
    return normalize(quote).strip(_EDGE).strip()


def verify_quote(quote: str, source_text: str) -> bool:
    """True if the quote appears in the source text, on word boundaries."""
    core = _core(quote)
    if not core:
        return False
    return re.search(rf"(?<!\w){re.escape(core)}(?!\w)", normalize(source_text)) is not None


def is_bare_answer(quote: str) -> bool:
    """A lone "yes", "no", "sure" and the like. Not evidence of anything."""
    words = re.findall(r"[\w']+", _core(quote))
    return not words or all(w in BARE_WORDS for w in words)


def locate_quote(
    quote: str, turns: list[tuple[int, str, str]], wanted_turn: int | None = None
) -> int | None:
    """The number of the candidate turn that contains the quote, or None.

    `turns` are (n, speaker, text). Only the candidate's own turns count; the interviewer's words
    are never evidence. A quote must sit inside one turn. If the turn the model named has it, that
    one is returned, otherwise the first turn that does.
    """
    found = [
        n for n, speaker, text in turns if speaker == "candidate" and verify_quote(quote, text)
    ]
    if not found:
        return None
    return wanted_turn if wanted_turn in found else found[0]
