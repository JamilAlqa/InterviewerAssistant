"""Keeping the recruiter summary plain: no pronouns for the candidate, no verdict.

Pure functions.
"""

import re

from app.interview.protected import remove_protected
from app.roles.names import names_client, scrub_client_name

_QUOTED = re.compile(r"[\"\u201c][^\"\u201c\u201d]*[\"\u201d]")
_PRONOUN = re.compile(
    r"\b(?:he|him|his|himself|she|her|hers|herself)\b", re.I
)
# A summary describes evidence. It never says whether to hire, advance or turn someone down.
_VERDICT = re.compile(
    r"\b(?:recommend\w*|reject\w*|decline\w*|disqualif\w*|should (?:not )?(?:be )?(?:hire|hired|"
    r"advance|advanced|proceed|move forward|interview\w*)|not (?:a )?(?:good )?fit|strong "
    r"candidate|weak candidate|good candidate|poor candidate|ideal candidate|pass on|top "
    r"candidate|best candidate|worth (?:a|an) interview)\b",
    re.I,
)
_SENTENCE = re.compile(r"\S.*?(?:[.!?]+(?=\s|$)|$)", re.DOTALL)


def _unquoted(sentence: str) -> str:
    return _QUOTED.sub(" ", sentence)


def problems(summary: str) -> list[str]:
    """What is wrong with the summary, in words to tell the model. Empty when it is fine."""
    found = []
    bare = _unquoted(summary)
    if m := _PRONOUN.search(bare):
        found.append(
            f'it uses the gendered word "{m.group()}" outside quoted words; refer to the candidate '
            'as "the candidate" and never use he, him, his, she, her or hers'
        )
    if m := _VERDICT.search(bare):
        found.append(
            f'it passes a verdict ("{m.group()}"); describe the evidence only, with no '
            "recommendation, rating of the person or rejection"
        )
    return found


def clean(summary: str, client_name: str | None) -> str:
    """The summary without sentences that break the rules, protected topics or a client name."""
    kept = [
        s.group().strip()
        for s in _SENTENCE.finditer(summary)
        if not _PRONOUN.search(_unquoted(s.group())) and not _VERDICT.search(_unquoted(s.group()))
    ]
    text = remove_protected(" ".join(kept)).strip()
    if client_name and names_client(text, client_name):
        text = scrub_client_name(text, client_name)
    return text
