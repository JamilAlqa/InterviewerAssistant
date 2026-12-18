"""Job description to RoleCard: one model call, a code check on the must-have count, one retry."""

import re
from pathlib import Path

from app.llm.client import LLMClient
from app.roles.names import core_words, names_client, scrub_client_name
from app.roles.schemas import Requirement, RoleCard

PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "jd_ingest.md"
MIN_MUST_HAVES = 3
MAX_MUST_HAVES = 5


class RoleCardError(ValueError):
    """The model did not produce a usable role card, even after one more try."""


WORK_AUTH = re.compile(
    r"work[- ]?authori[sz]|authori[sz]ed to work|eligible to work|right to work|work permit"
    r"|legally (?:able|permitted|entitled) to work|\bvisas?\b|\bh-?1-?b\b|green[- ]?card"
    r"|citizenship|\b(?:u\.?s\.?a?|american)\s+citizens?\b|\bcitizens? of\b"
    r"|(?:visa|work|immigration|employment)\s+sponsorship|sponsor(?:ed|ing)? (?:a |your )?visa"
    r"|\b(?:no|requires?|needs?|employer)\s+sponsorship"
    r"|without (?:needing |requiring |the need for |a need for )?sponsorship"
    r"|(?<!executive )\bsponsorship (?:is |will be )?(?:not )?(?:required|needed|available|offered)"
    r"|authori[sz]ation to work\b|eligible for (?:u\.?s\.? )?employment"
    r"|able to work\b[^.;]{0,40}\blegally\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*([kK])?(?![\d,])")


def _work_auth(r: Requirement) -> bool:
    return bool(WORK_AUTH.search(" ".join([r.label, r.description, *r.recognize_by])))


def _count_problem(card: RoleCard) -> str | None:
    n = len(card.must_haves)
    if MIN_MUST_HAVES <= n <= MAX_MUST_HAVES:
        return None
    return (
        f"You listed {n} must-haves. A role card needs {MIN_MUST_HAVES} to {MAX_MUST_HAVES}: only "
        "true dealbreakers, with the rest under nice_to_haves."
    )


def _facing_text(card: RoleCard) -> list[str]:
    return [card.title, *card.title_variants, card.public_summary]


def _problems(card: RoleCard, client_name: str | None) -> list[str]:
    found = []
    if (p := _count_problem(card)) is not None:
        found.append(p)
    bad = [r.label for r in (*card.must_haves, *card.nice_to_haves) if _work_auth(r)]
    if bad:
        found.append(
            f"These requirements are about work authorization, visa or citizenship: {bad}. "
            "Remove them: work authorization is a separate flag, never a requirement."
        )
    if client_name and any(names_client(t, client_name) for t in _facing_text(card)):
        found.append(
            f'The title, title_variants or public_summary use the client name "{client_name}" '
            "(or part of it). Candidates see these fields: leave the client name out entirely."
        )
    return found


def _stated_pay(jd_text: str) -> set[int]:
    values: set[int] = set()
    bare: list[float] = []
    has_k = False
    for m in _NUMBER.finditer(jd_text):
        n = float(m.group(1).replace(",", ""))
        if m.group(2):
            has_k = True
            values.add(round(n * 1000))
        else:
            values.add(round(n))
            if 10 <= n < 1000:
                bare.append(n)
    if has_k:  # "$180 - $220K": the first figure shares the K
        values.update(round(n * 1000) for n in bare)
    return values


def _finalize(card: RoleCard, jd_text: str, client_name: str | None) -> RoleCard:
    stated = _stated_pay(jd_text)
    update: dict = {
        "must_haves": [r for r in card.must_haves if not _work_auth(r)],
        "nice_to_haves": [r for r in card.nice_to_haves if not _work_auth(r)],
        "pay_min": card.pay_min if card.pay_min in stated else None,
        "pay_max": card.pay_max if card.pay_max in stated else None,
    }
    if client_name and core_words(client_name):
        update["title"] = scrub_client_name(card.title, client_name)
        update["title_variants"] = [scrub_client_name(t, client_name) for t in card.title_variants]
        update["public_summary"] = scrub_client_name(card.public_summary, client_name)
    out = card.model_copy(update=update)
    if client_name and any(names_client(t, client_name) for t in _facing_text(out)):
        raise RoleCardError("the client name could not be removed from the role card")
    if (p := _count_problem(out)) is not None:
        raise RoleCardError(f"after a second try: {p}")
    return out


def _user_message(jd_text: str, client_name: str | None) -> str:
    note = ""
    if client_name:
        note = (
            f'\nThe client is "{client_name}". Do not use that name in title, title_variants or '
            "public_summary.\n"
        )
    return f"{note}\n<job_description>\n{jd_text}\n</job_description>"


async def ingest_jd(jd_text: str, llm: LLMClient, *, client_name: str | None = None) -> RoleCard:
    """One model call; if the card has a problem, one more call with the problems stated.

    Whatever is still wrong after that is fixed in code: work-authorization requirements are
    dropped, the client name is replaced, unstated pay is nulled. Too few or too many must-haves
    raises RoleCardError.
    """
    if not jd_text.strip():
        raise RoleCardError("the job description is empty")
    system = PROMPT_PATH.read_text()
    messages: list[dict] = [{"role": "user", "content": _user_message(jd_text, client_name)}]

    async def ask() -> RoleCard:
        return await llm.parse(
            purpose="jd_ingest", system=system, messages=messages, schema=RoleCard, effort="medium"
        )

    card = await ask()
    problems = _problems(card, client_name)
    if problems:
        messages = [
            *messages,
            {"role": "assistant", "content": card.model_dump_json()},
            {
                "role": "user",
                "content": " ".join(problems) + " Produce the whole role card again.",
            },
        ]
        card = await ask()
    return _finalize(card, jd_text, client_name)
