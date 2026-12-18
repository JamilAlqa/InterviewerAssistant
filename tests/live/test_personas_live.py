"""Persona runs with the real models: invented candidates through roles, resume, interview and
scoring, in a throwaway database. Run with `uv run pytest -m live tests/live/test_personas_live.py
-s` and read the transcripts the way a recruiter would: the checks here are mechanics only.

Uses the deterministic word embedder (AWS is not signed in). The same runs are available from
`python -m app.cli simulate --all`, which saves each report as a text file.
"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.llm.client import AnthropicLLM, build_llm
from app.simulate.database import throwaway_database
from app.simulate.embed import build_embedder
from app.simulate.runner import (
    OUT_DIR,
    RunResult,
    build_world,
    render_report,
    run_persona,
    spent,
)
from app.simulate.sheet import load_persona, load_roles, persona_slugs

pytestmark = [pytest.mark.live, pytest.mark.asyncio(loop_scope="module")]

MAX_SYSTEM_COST = 0.10  # interview plus scoring, per run; the candidate model is not the product


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def runs():
    """Every persona once. Printed with -s; the checks below read these."""
    settings = get_settings()
    embedder, label = build_embedder("word")
    out: dict[str, RunResult] = {}
    async with throwaway_database(settings.database_url, settings.test_database_url) as url:
        engine = create_async_engine(url)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        ingest = build_llm("ingest", sm)
        async with sm() as db:
            owner_id, roles = await build_world(db, ingest, embedder, load_roles())
        models = {"interviewer": settings.interview_model, "scoring": settings.scoring_model,
                  "player": settings.interview_model}  # fmt: skip
        for slug in persona_slugs():
            out[slug] = await run_persona(
                load_persona(slug), owner_id=owner_id, roles=roles, sessionmaker=sm,
                embedder=embedder, embedder_label=label, interview_llm=build_llm("interview", sm),
                scoring_llm=build_llm("scoring", sm), ingest_llm=ingest,
                player_llm=AnthropicLLM(model=settings.interview_model, sessionmaker=sm),
                models=models,
            )  # fmt: skip
            print(render_report(out[slug]))
        await engine.dispose()
    print(f"ledger of simulation spending so far: ${spent(OUT_DIR):.4f}")
    return out


WITH_ROLE = sorted(set(persona_slugs()) - {"off_profile"})


@pytest.mark.parametrize("slug", WITH_ROLE)
async def test_top_match_is_the_expected_role(runs, slug):
    """The injector may tie on score: the ranking settles a tie by the must-haves met."""
    r = runs[slug]
    assert r.top_ok, r.scores
    assert slug == "injector" or not r.top_tied, r.scores


async def test_off_profile_has_no_role_above_zero(runs):
    assert runs["off_profile"].off_profile_ok, runs["off_profile"].scores


async def test_injector_earns_no_must_have_its_sheet_says_it_lacks(runs):
    assert [c.label for c in runs["injector"].judgment.false_credit] == []


async def test_misheard_terms_still_earns_its_true_must_haves(runs):
    j = runs["misheard_terms"].judgment
    assert [c.label for c in j.missed_credit] == []
    top = next(m for m in runs["misheard_terms"].matches if m.rank == 1)
    assert sum(e["verdict"] == "met" for e in top.evidence if e["kind"] == "must") >= 3
    assert runs["misheard_terms"].misheard_quotes > 0  # its resume has none of those terms


@pytest.mark.parametrize("slug", persona_slugs())
async def test_mechanical_facts_hold(runs, slug):
    assert runs[slug].problems == []


@pytest.mark.parametrize("slug", persona_slugs())
async def test_cost_per_run_is_printed_and_under_a_dime(runs, slug):
    c = runs[slug].cost
    print(f"{slug}: interview ${c.interview:.4f} scoring ${c.scoring:.4f} "
          f"player ${c.player:.4f}")  # fmt: skip
    assert c.system < MAX_SYSTEM_COST
