"""How well the real model reads spoken answers, over the table in fixtures/spoken_answers.yaml.

Each case goes through the production call and the production code checks. Run with `-s` and read
the misses. `test_worked_on` covers the cases the prompts were written against, `test_set_aside`
those kept apart: do not tune the prompts on them. A whole run costs about two cents.
"""

import asyncio
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from app.db.models import LLMCall
from app.llm.client import LLMError, build_llm
from app.matching.answers import check_answers, read_answers
from app.matching.claims import read_words
from app.matching.location import location_fit

pytestmark = pytest.mark.live

CASES = yaml.safe_load(
    (Path(__file__).parent.parent / "fixtures" / "spoken_answers.yaml").read_text()
)
QUESTIONS = {
    "work_auth": "Are you authorized to work in the US, and would you need sponsorship?",
    "pay": "What pay are you hoping for in your next role?",
    "location": "Where are you based, and would you like onsite, hybrid or remote work?",
}
# Haiku 5.5 list prices per million tokens; cache reads cost a tenth, cache writes 1.25 times.
IN, OUT = 0.10, 0.50
MAX_NEEDLESS = 0.05


def cost_of(calls) -> float:
    return sum(
        c.input_tokens * IN + c.output_tokens * OUT + c.cache_read_tokens * IN * 0.1
        + c.cache_creation_tokens * IN * 1.25
        for c in calls
    ) / 1e6  # fmt: skip


def turns_of(group: str, case: dict) -> list[tuple[int, str, str]]:
    lines = case.get("turns") or [case.get("ask", QUESTIONS[group]), case["say"]]
    speakers = ("interviewer", "candidate")
    return [(n + 1, speakers[n % 2], text) for n, text in enumerate(lines)]


async def read_one(llm, group: str, case: dict):
    """(what the system would tell the recruiter, what the model returned)"""
    turns = turns_of(group, case)
    try:
        raw = await read_answers(llm, turns, None)
    except LLMError as err:
        pytest.fail(f"the model call failed: {err}")
    got = check_answers(raw, turns, declined_auth=False)
    if group == "work_auth":
        return got.auth.authorized, (raw.authorized, raw.needs_sponsorship)
    if group == "pay":
        return got.pay.range and [v and v / 1000 for v in got.pay.range], raw.pay
    return location_fit(got.location, *case["role"]), (raw.place, raw.relocation, raw.work_model)


async def check(committed_db, group: str, sources: tuple[str, ...]) -> None:
    llm = build_llm("scoring", committed_db)
    cases = [c for c in CASES[group] if c["from"] in sources]
    gate = asyncio.Semaphore(8)

    async def gated(case):
        async with gate:
            return await read_one(llm, group, case)

    nothing = "neither" if group == "claims" else None
    if group == "claims":
        readings = await read_words(llm, [(c["req"], c["words"]) for c in cases], None, gate)
        assert None not in readings, "the model call failed"
        got = [(r, "") for r in readings]
    else:
        got = await asyncio.gather(*(gated(c) for c in cases))
    right, clear, false_claims, needless = 0, 0, [], []
    for case, (value, raw) in zip(cases, got, strict=True):
        expect = case["expect"]
        any_of = expect if group == "work_auth" and isinstance(expect, list) else [expect]
        clear += nothing not in any_of
        if value in any_of:
            right += 1
            continue
        words = case.get("words") or case.get("say") or " / ".join(case["turns"][1::2])
        line = f"[{case['from']}] {words!r}: expected {expect}, got {value}  {raw}"
        (needless if value == nothing else false_claims).append(line)
    async with committed_db() as db:
        calls = list(await db.scalars(select(LLMCall)))
    print(f"\n{group} ({', '.join(sources)}): {right} of {len(cases)} right, "
          f"{len(false_claims)} false claims, {len(needless)} needless unknowns of {clear} clear "
          f"answers; {len(calls)} calls, about ${cost_of(calls):.4f}")  # fmt: skip
    for kind, lines in (("FALSE CLAIM", false_claims), ("NEEDLESS UNKNOWN", needless)):
        for line in lines:
            print(f"  {kind} {line}")
    assert not false_claims
    assert len(needless) <= MAX_NEEDLESS * clear


@pytest.mark.parametrize("group", list(CASES))
async def test_worked_on(committed_db, group):
    await check(committed_db, group, ("brief", "own"))


@pytest.mark.parametrize("group", list(CASES))
async def test_set_aside(committed_db, group):
    await check(committed_db, group, ("aside",))
