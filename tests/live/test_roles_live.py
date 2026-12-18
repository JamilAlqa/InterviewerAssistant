from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.llm.client import build_llm
from app.roles.ingest import ingest_jd

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
SAMPLES = ["data-engineer", "forward-deployed-ai", "remote-niche"]


@pytest.fixture
async def llm(test_db_url):
    engine = create_async_engine(test_db_url)
    yield build_llm("ingest", async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


@pytest.mark.parametrize("name", SAMPLES)
async def test_must_haves_between_3_and_5(llm, name):
    card = await ingest_jd((FIXTURES / f"sample-jd-{name}.md").read_text(), llm)
    print(
        f"\n[{name}] {card.title} | {card.location} | {card.work_model} "
        f"| pay {card.pay_min}-{card.pay_max}"
    )
    for r in card.must_haves:
        print(f"  must: {r.label} -> {r.recognize_by}")
    assert 3 <= len(card.must_haves) <= 5
    assert all(r.recognize_by for r in card.must_haves)
    assert not any(
        w in (r.label + r.description).lower()
        for r in card.must_haves
        for w in ("authoriz", "visa", "citizen", "sponsor")
    )


async def test_public_summary_omits_client_name(llm, session):
    from app.db.models import Recruiter
    from app.roles.names import core_words
    from app.roles.service import create_role

    owner = Recruiter(email="live-roles@x.test", password_hash="x")
    session.add(owner)
    await session.flush()
    client = "Northwind Freight Logistics"
    jd = (FIXTURES / "sample-jd-acme-client.md").read_text()
    role = await create_role(session, owner.id, jd, llm, client_name=client)
    print(f"\n[client] {role.title} | {role.card['title_variants']} | {role.public_summary}")
    fields = [role.title, role.public_summary, *role.card["title_variants"], role.card["title"]]
    # Variants a model might write, not only the exact phrase.
    needles = ["northwind"] + ["".join(core_words(client)).lower()]
    for text in fields:
        flat = "".join(ch for ch in text.lower() if ch.isalnum())
        assert not any(n in flat for n in needles), text
    assert role.client_name == client
