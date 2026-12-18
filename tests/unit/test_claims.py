"""The second reading: what it sees, how answers map back, and what happens when it fails."""

import json

from app.llm.client import FakeLLM, LLMRefused
from app.matching.claims import BATCH, PURPOSE, Claim, Reading, Readings, second_reading


def claim(i=0, verdict="met"):
    return Claim(requirement=f"Skill {i}: Did it.", verdict=verdict,
                 words=f"I did {i} for years.", quote=f"I did {i}", source="transcript",
                 turn_n=2)  # fmt: skip


def readings(*pairs):
    return Readings(readings=[Reading(id=i, named="it", reading=r) for i, r in pairs])


async def test_a_claim_needs_both_readings():
    claims = [claim(0), claim(1), claim(2), claim(3, "contradicted"), claim(4, "contradicted")]
    llm = FakeLLM([readings((1, "shows_it"), (2, "rules_it_out"), (3, "neither"),
                            (4, "rules_it_out"), (5, "shows_it"))])  # fmt: skip
    assert await second_reading(llm, claims, None) == [True, False, False, True, False]
    assert llm.calls[0]["purpose"] == PURPOSE == "scoring_check"


async def test_the_second_reader_never_sees_the_first_verdict_or_where_it_came_from():
    llm = FakeLLM([readings((1, "shows_it"))])
    await second_reading(llm, [claim(0)], None)
    items = json.loads(llm.calls[0]["messages"][0]["content"])
    assert items == [{"id": 1, "requirement": "Skill 0: Did it.", "words": "I did 0 for years."}]


async def test_missing_unknown_and_repeated_ids():
    llm = FakeLLM([readings((2, "shows_it"), (9, "shows_it"), (0, "shows_it"), (3, "shows_it"),
                            (3, "neither"))])  # fmt: skip
    # 1 has no answer, 9 and 0 do not exist, 3 has two answers that differ
    assert await second_reading(llm, [claim(0), claim(1), claim(2)], None) == [False, True, False]


async def test_a_reading_that_names_no_subject_shows_nothing():
    llm = FakeLLM([Readings(readings=[Reading(id=1, named=" ", reading="shows_it")])])
    assert await second_reading(llm, [claim(0)], None) == [False]


async def test_no_claims_no_call():
    llm = FakeLLM([])
    assert await second_reading(llm, [], None) == [] and llm.calls == []


async def test_many_claims_go_in_batches_and_one_failed_batch_is_reported_as_none():
    class ByBatch:
        calls = 0

        async def parse(self, *, messages, **kw):
            self.calls += 1
            items = json.loads(messages[0]["content"])
            assert [i["id"] for i in items] == list(range(1, len(items) + 1))
            if items[0]["requirement"].startswith("Skill 0:"):
                raise LLMRefused("no")
            return readings(*[(i["id"], "shows_it") for i in items])

    llm = ByBatch()
    got = await second_reading(llm, [claim(i) for i in range(BATCH + 3)], None)
    assert llm.calls == 2
    assert got == [None] * BATCH + [True] * 3
