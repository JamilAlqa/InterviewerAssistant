"""Checking that a quote really is in the text it is said to come from. Pure functions.

No fuzzy matching: the quote must appear as written, apart from case, runs of whitespace, curly
versus straight quotes, kinds of dash, and punctuation at either end. It must start and end on word
boundaries, and "..." is not a join: a quote with an ellipsis only matches text that has one.

What counts is the whole sentence around the match (`sentence_around`), or the line or bullet of a
resume (`line_around`), as an exact slice of the source, so that "managed people" can never stand
for "I have never managed people". A very long one is stored shortened (`shorten`). It also has to
say something: "Yes, I have." is the interviewer's question answered, not evidence (`has_content`).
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

# Words that say nothing without the question: pronouns, auxiliaries, agreement, filler and light
# verbs ("I have used it"). Apostrophes split words, so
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
    """False for a purely bare answer: only pronouns, auxiliaries, agreement, filler and light
    verbs ("Yes, I have done that"). Whether the words show anything is for the model to read.

    `terms` are the requirement's label and keywords; one of them in the quote is content even when
    it looks like a light word ("Go").
    """
    core = _core(quote)
    if any(w not in _STOP for w in re.findall(r"[a-z0-9]+", core)):
        return True
    return any(find_quote_span(t, core) for t in terms)


MAX_QUOTE = 400  # longer stretches are cut, except where that would lose a negation
_SENTENCE_END = re.compile(r"[.!?]+[\"')\u201d\u2019]*(?=\s)|\n")
_ABBREVIATION = re.compile(r"\b(?:[a-z]|e\.g|i\.e|u\.s|etc|vs|dr|mrs?|ms|st)\.$", re.I)
_LINE_END = re.compile(r"\n(?!\s+[^\s\-*\u2022\u00b7\u25cf\u2023])")  # an indented line goes on
_BULLET = re.compile(r"[\s\-*\u2022\u00b7\u25cf\u2023\u2013\u2014]+")
_NEGATION = re.compile(
    r"\b(?:not|never|nor|neither|none|nobody|nothing|nowhere|without|cannot|hardly|barely|rarely|"
    r"seldom|lack\w*|unable|no|nope)\b|n['\u2019]t\b",
    re.I,
)


def shorten(text: str, outer: tuple[int, int], inner: tuple[int, int]) -> tuple[int, int]:
    """`outer`, or if it is too long a stretch of whole words around `inner`. A side is never cut
    past a negation."""
    start, end = outer
    if end - start <= MAX_QUOTE:
        return start, end
    room = max(MAX_QUOTE - (inner[1] - inner[0]), 0) // 2
    left, right = max(inner[0] - room, start), min(inner[1] + room, end)
    negations = list(_NEGATION.finditer(text, start, end))
    before = [m.start() for m in negations if m.start() < left]
    after = [m.end() for m in negations if m.end() > right]
    if before:
        left = max(before[0] - 40, start)  # with a few words of its own clause
    if after:
        right = after[-1]
    while left > start and not text[left - 1].isspace():
        left -= 1
    while right < end and not text[right].isspace():
        right += 1
    return left, right


def _between(text: str, span: tuple[int, int], cuts: list[int]) -> tuple[int, int]:
    """From the last cut before the span to the first one after it, without outer white space."""
    start = max((c for c in cuts if c <= span[0]), default=0)
    end = min((c for c in cuts if c >= span[1]), default=len(text))
    while start < span[0] and text[start].isspace():
        start += 1
    while end > span[1] and text[end - 1].isspace():
        end -= 1
    return start, end


def sentence_around(text: str, span: tuple[int, int]) -> tuple[int, int]:
    """(start, end) of the whole sentence, or sentences, that the span sits in."""
    cuts = [
        m.end()
        for m in _SENTENCE_END.finditer(text)
        if not _ABBREVIATION.search(text[max(m.end() - 8, 0) : m.end()])
    ]
    return _between(text, span, cuts)


def line_around(text: str, span: tuple[int, int]) -> tuple[int, int]:
    """(start, end) of the resume line or bullet that the span sits in, without the bullet mark."""
    start, end = _between(text, span, [m.end() for m in _LINE_END.finditer(text)])
    mark = _BULLET.match(text, start, span[0])
    return (mark.end() if mark else start), end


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
