"""Whether the real model says rightly if the work authorization question was answered.

Run with `-s` and read the table. Each case is one turn of the production engine. A whole run costs
about two cents.
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from app.db.models import LLMCall
from app.embeddings.fake import FakeEmbedder
from app.interview.engine import InterviewEngine, RoleView
from app.interview.facts import AUTH_ANSWERED, asks_about_authorization
from app.interview.state import AUTH, InterviewState, Line
from app.llm.client import build_llm
from app.simulate.judge import call_cost
from tests.live.test_interview_live import CARDS, PROFILE
from tests.unit.interview_helpers import role_ids, unit

pytestmark = pytest.mark.live

CASES = yaml.safe_load(
    (Path(__file__).parent.parent / "fixtures" / "authorization_answers.yaml").read_text()
)
TALK = [
    ("interviewer", "Hi Dana, what are you working on at the moment?"),
    ("candidate", "I move our nightly claims jobs to streaming, mostly in Spark."),
    ("interviewer", "What are you looking for in your next role?"),
    ("candidate", "To be closer to the people who use what I build."),
    ("interviewer", "Are you authorized to work in the US, and would you need sponsorship?"),
]


@pytest.mark.parametrize("part", list(CASES))
async def test_the_model_tells_answers_from_the_rest(committed_db, part):
    llm = build_llm("interview", committed_db)
    limit = asyncio.Semaphore(4)

    async def turn(answer: str):
        roles = [
            RoleView(id=rid, card=c, client_name=None, is_public=False, must_have_vecs=[unit(i)])
            for i, (rid, c) in enumerate(zip(role_ids(len(CARDS)), CARDS, strict=True))
        ]
        eng = InterviewEngine(
            llm, FakeEmbedder(), roles, PROFILE,
            InterviewState(phase="opening", roles_in_play=role_ids(3), role_ids=role_ids(3),
                           started_at=datetime.now(UTC), last_active_at=datetime.now(UTC)),
            history=[Line(speaker=s, text=t) for s, t in TALK],
        )  # fmt: skip
        async with limit:
            out = await eng.respond(answer)
        return AUTH in eng.state.covered_topics, eng.state, out.text

    cases = [(kind == "answered", text) for kind in CASES[part]
             for text in CASES[part][kind]]  # fmt: skip
    results = await asyncio.gather(*(turn(text) for _, text in cases))
    wrong = 0
    for (expected, text), (got, state, reply) in zip(cases, results, strict=True):
        again = asks_about_authorization(reply)
        wrong += got is not expected or (expected and again)
        print(f"{'ok ' if got is expected else 'BAD'} | {text} | expected "
              f"{'answered' if expected else 'open'} | got {'answered' if got else 'open'} | "
              f"asks again: {'yes' if again else 'no'} | {reply}")  # fmt: skip
        assert state.facts.get(AUTH) in (None, AUTH_ANSWERED)
    async with committed_db() as db:
        calls = list(await db.scalars(select(LLMCall)))
    usd = sum(call_cost(c.model, c.input_tokens, c.output_tokens, c.cache_read_tokens,
                        c.cache_creation_tokens) for c in calls)  # fmt: skip
    print(f"{len(cases)} cases, {wrong} wrong, {len(calls)} calls, ${usd:.4f}")
    assert wrong <= 2
