"""Job description to RoleCard: one model call, a code check on the must-have count, one retry."""

from pathlib import Path

from app.llm.client import LLMClient
from app.roles.schemas import RoleCard

PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "jd_ingest.md"
MIN_MUST_HAVES = 3
MAX_MUST_HAVES = 5


class RoleCardError(ValueError):
    """The model did not produce a usable role card, even after one more try."""


def _problem(card: RoleCard) -> str | None:
    n = len(card.must_haves)
    if MIN_MUST_HAVES <= n <= MAX_MUST_HAVES:
        return None
    return (
        f"You listed {n} must-haves. A role card needs {MIN_MUST_HAVES} to {MAX_MUST_HAVES}: only "
        "true dealbreakers, with the rest under nice_to_haves."
    )


def _user_message(jd_text: str, client_name: str | None) -> str:
    note = ""
    if client_name:
        note = (
            f'\nThe client is "{client_name}". Do not use that name in title or public_summary.\n'
        )
    return f"{note}\n<job_description>\n{jd_text}\n</job_description>"


async def ingest_jd(jd_text: str, llm: LLMClient, *, client_name: str | None = None) -> RoleCard:
    if not jd_text.strip():
        raise RoleCardError("the job description is empty")
    system = PROMPT_PATH.read_text()
    messages: list[dict] = [{"role": "user", "content": _user_message(jd_text, client_name)}]

    async def ask() -> RoleCard:
        return await llm.parse(
            purpose="jd_ingest", system=system, messages=messages, schema=RoleCard, effort="medium"
        )

    card = await ask()
    problem = _problem(card)
    if problem is None:
        return card
    messages = [
        *messages,
        {"role": "assistant", "content": card.model_dump_json()},
        {"role": "user", "content": f"{problem} Produce the whole role card again."},
    ]
    card = await ask()
    problem = _problem(card)
    if problem is not None:
        raise RoleCardError(f"after a second try: {problem}")
    return card
