"""The second reading of every claim, independent of the first.

The per-role calls say what they think a quote shows. Before anything is credited, one more call
reads each claim cold: the requirement and the candidate's own sentence, nothing else. It does not
see the interviewer's question (so "Yes, I have experience with that" shows nothing), nor the first
verdict. A claim counts only when both readings agree.
"""

import asyncio
import json
import logging
import uuid
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.llm.client import LLMClient, LLMError

log = logging.getLogger(__name__)

PURPOSE = "scoring_check"
EFFORT = "medium"
BATCH = 20  # claims per call
SYSTEM = (
    (Path(__file__).parent.parent / "llm" / "prompts" / "scoring_check.md").read_text().strip()
)


@dataclass(frozen=True)
class Claim:
    """A verdict of the first reading whose quote was found in the source."""

    requirement: str  # "label: description", without the client's name
    verdict: Literal["met", "contradicted"]
    words: str  # the whole sentence, or the resume's line: what is read again
    quote: str  # what is stored: the same words, shortened if they are very long
    source: Literal["resume", "transcript"]
    turn_n: int | None


class Reading(BaseModel):
    id: int
    named: str  # the subject the words name; asked first, so that the reading rests on it
    reading: Literal["shows_it", "rules_it_out", "neither"]


class Readings(BaseModel):
    readings: list[Reading]


_AGREES = {"met": "shows_it", "contradicted": "rules_it_out"}


async def _read_batch(
    llm: LLMClient, pairs: list[tuple[str, str]], interview_id: uuid.UUID | None,
    gate: AbstractAsyncContextManager,
) -> list[str]:  # fmt: skip
    """The reading of each pair. A failed call is tried once more; the second failure is raised."""
    items = [{"id": n, "requirement": r, "words": w} for n, (r, w) in enumerate(pairs, start=1)]

    async def call() -> Readings:
        async with gate:
            return await llm.parse(
                purpose=PURPOSE,
                system=SYSTEM,
                messages=[{"role": "user", "content": json.dumps(items, ensure_ascii=False)}],
                schema=Readings,
                effort=EFFORT,
                interview_id=interview_id,
            )

    try:
        out = await call()
    except LLMError as err:  # includes refusals
        log.warning("the second reading of %d claims failed, trying again: %s", len(pairs), err)
        out = await call()
    said: dict[int, set[str]] = {}
    for r in out.readings:
        said.setdefault(r.id, set()).add(r.reading if r.named.strip() else "neither")
    # No answer for an id, or two that differ, says nothing.
    answers = [said.get(n, set()) for n in range(1, len(pairs) + 1)]
    return [next(iter(a)) if len(a) == 1 else "neither" for a in answers]


async def read_words(
    llm: LLMClient, pairs: list[tuple[str, str]], interview_id: uuid.UUID | None = None,
    gate: AbstractAsyncContextManager | None = None,
) -> list[str]:  # fmt: skip
    """What the words of each (requirement, words) pair say about the requirement. `gate` limits how
    many calls run at once. Raises LLMError if a call fails twice."""
    batches = [pairs[i : i + BATCH] for i in range(0, len(pairs), BATCH)]
    got = await asyncio.gather(
        *(_read_batch(llm, b, interview_id, gate or nullcontext()) for b in batches),
        return_exceptions=True,  # so that no call is left running when another one fails
    )
    for batch in got:
        if isinstance(batch, BaseException):
            raise batch
    return [reading for batch in got for reading in batch]


async def second_reading(
    llm: LLMClient, claims: list[Claim], interview_id: uuid.UUID | None,
    gate: AbstractAsyncContextManager | None = None,
) -> list[bool]:  # fmt: skip
    """For each claim, whether the second reading agrees. Raises LLMError if a call fails twice."""
    readings = await read_words(llm, [(c.requirement, c.words) for c in claims], interview_id, gate)
    return [r == _AGREES[c.verdict] for r, c in zip(readings, claims, strict=True)]
