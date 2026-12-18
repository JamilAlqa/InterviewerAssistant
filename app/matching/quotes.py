"""Checking that a quote really is in the text it is said to come from. Pure functions.

No fuzzy matching: the quote must appear as written, apart from case, runs of whitespace, curly
versus straight quotes, kinds of dash, and punctuation at either end. It must start and end on word
boundaries, and "..." is not a join: a quote with an ellipsis only matches text that has one.
A match gives back the exact slice of the source, which is what gets stored.

A quote also has to say something: "Yes, I have." is the interviewer's question answered, not
evidence (`has_content`). And it must not be clipped out of a negation (`negated_before`).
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

# Words that cannot make a quote evidence: pronouns, auxiliaries, agreement, filler, and verbs so
# light that "I have used it" says nothing without the question. Apostrophes split words, so
# "haven't" is "haven" and "t", "that's" is "that" and "s".
_STOP = frozenset(
    """
    a an the and or but nor so yet if then than as at by for from in into of on onto to up with
    about over after before again also just only even still too very really quite much more most
    some any all each both either neither no not never none nothing
    i me my mine myself you your yours we us our ours they them their theirs he him his she her
    it its this that these those there here what which who whom whose where when why how
    am is are was were be been being have has had having do does did done doing will would shall
    should can could may might must cannot ve ll re d s m t don didn doesn haven hasn hadn isn
    aren wasn weren won wouldn couldn shouldn
    yes yeah yep yup yea sure nope nah ok okay correct right absolutely definitely certainly
    indeed exactly true false course
    uh um er huh mm mhm hmm well like mean know knew see think thought guess believe suppose
    please thanks thank
    thing things stuff one ones something anything everything way lot bit kind sort
    use used using uses work worked working make made making get got getting go went going gone
    take took run ran running build built building say said tell told give gave ever before
    already always often sometimes now then today
    """.split()
)


def _fold(text: str) -> tuple[str, list[int]]:
    """Folded text (case, quote and dash kinds, one space per run) and each char's source index."""
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).translate(_QUOTES).casefold():
            if c.isspace():
                if out and out[-1] == " ":
                    continue
                c = " "
            out.append(c)
            index.append(i)
    return "".join(out), index


def normalize(text: str) -> str:
    """Lower case, straight quotes and dashes, one space between words."""
    return _fold(text)[0].strip()


def _core(quote: str) -> str:
    return _fold(quote)[0].strip().strip(_EDGE).strip()


def find_quote_span(quote: str, source_text: str) -> tuple[int, int] | None:
    """(start, end) in the source of the first match of the quote, on word boundaries."""
    core = _core(quote)
    if not core:
        return None
    folded, index = _fold(source_text)
    m = re.search(rf"(?<!\w){re.escape(core)}(?!\w)", folded)
    if m is None:
        return None
    return index[m.start()], index[m.end() - 1] + 1


def find_quote(quote: str, source_text: str) -> str | None:
    """The exact words of the source that the quote matches, or None."""
    span = find_quote_span(quote, source_text)
    return None if span is None else source_text[span[0] : span[1]]


def verify_quote(quote: str, source_text: str) -> bool:
    """True if the quote appears in the source text, on word boundaries."""
    return find_quote_span(quote, source_text) is not None


def is_bare_answer(quote: str) -> bool:
    """A lone "yes", "no", "sure" and the like. Not evidence of anything."""
    words = re.findall(r"[\w']+", _core(quote))
    return not words or all(w in BARE_WORDS for w in words)


def has_content(quote: str, terms: list[str]) -> bool:
    """True if the quote says something: a word that is not a pronoun, auxiliary, agreement,
    filler or light verb, and at least three words unless one is a term of the requirement.

    `terms` are the requirement's label and keywords.
    """
    words = re.findall(r"[a-z0-9]+", _core(quote))
    if not any(w not in _STOP for w in words):
        return False
    if len(words) >= 3:
        return True
    wanted = {w for t in terms for w in re.findall(r"[a-z0-9]+", normalize(t)) if w not in _STOP}
    return any(w in wanted for w in words)


_CLAUSE_CUT = re.compile(r"[.!?;:\n]|\b(?:but|however|although|though|while|whereas|yet)\b", re.I)
_NEGATION = re.compile(
    r"\b(?:not|never|nor|neither|none|nobody|nothing|nowhere|without|cannot|hardly|barely|rarely|"
    r"seldom|lack|lacks|lacking|unable|nope)\b|n't\b|\bno\b(?!\s*[,.!?;:])",
    re.I,
)


def negated_before(source_text: str, span: tuple[int, int]) -> bool:
    """True if a negation comes before the quote in its own clause: the quote was clipped out of
    "I have never managed people" and would say the opposite.

    Clauses end at . ! ? ; : and at "but", "however" and the like. A "no," that answers a question
    is not a negation of what follows.
    """
    prefix = source_text[: span[0]].translate(_QUOTES)
    cuts = list(_CLAUSE_CUT.finditer(prefix))
    clause = prefix[cuts[-1].end() :] if cuts else prefix
    return _NEGATION.search(clause) is not None


def locate_quote(
    quote: str, turns: list[tuple[int, str, str]], wanted_turn: int | None = None
) -> tuple[int, str] | None:
    """(turn number, exact words) of the candidate turn that contains the quote, or None.

    `turns` are (n, speaker, text). Only the candidate's own turns count; the interviewer's words
    are never evidence. A quote must sit inside one turn. If the turn the model named has it, that
    one is used, otherwise the first turn that does.
    """
    found = [
        (n, exact)
        for n, speaker, text in turns
        if speaker == "candidate" and (exact := find_quote(quote, text)) is not None
    ]
    if not found:
        return None
    return next((f for f in found if f[0] == wanted_turn), found[0])
