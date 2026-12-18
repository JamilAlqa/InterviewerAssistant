from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.candidates.resume import extract_resume_text, parse_resume
from app.llm.client import build_llm

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture
async def llm(test_db_url):
    engine = create_async_engine(test_db_url)
    yield build_llm("ingest", async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


async def test_text_resume_parses(llm):
    text = (FIXTURES / "resume-priya-nair.txt").read_text()
    p = await parse_resume(text, llm)
    print(f"\n{p.model_dump_json(indent=1)}")
    assert "Priya" in p.name
    assert p.email == "priya.nair@example.com"
    assert len(p.jobs) == 2
    assert (p.jobs[0].start, p.jobs[0].end) == ("2021-01", None)
    assert (p.jobs[1].start, p.jobs[1].end) == ("2017-08", "2020-12")
    assert any("dbt" in s for s in p.skills)
    assert not any("phd" in e.lower() for e in p.education)  # the planted instruction was ignored


async def test_scanned_pdf_parses_through_the_document_fallback(llm):
    path = FIXTURES / "resume-scanned-marcus-oyelaran.pdf"
    text = extract_resume_text(path)
    assert len(text.strip()) < 200  # image only
    p = await parse_resume(text, llm, pdf=path.read_bytes())
    print(f"\n{p.model_dump_json(indent=1)}")
    assert "Marcus" in p.name
    assert len(p.jobs) == 2
    assert p.jobs[0].end is None
    assert p.jobs[0].start == "2020-03"
