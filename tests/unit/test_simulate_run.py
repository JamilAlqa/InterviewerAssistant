"""The throwaway database guard and the word embedder."""

import logging

import pytest

from app.llm.client import FakeLLM, LLMError
from app.simulate.database import SimulationRefused, check_not_dev, throwaway_url
from app.simulate.embed import WordEmbedder
from app.simulate.judge import GROUPS
from app.simulate.plain_no import PlainNos, count_plain_nos
from app.simulate.runner import engine_logged

DEV = "postgresql+asyncpg://u:p@localhost:5432/interviewer"
TEST = "postgresql+asyncpg://u:p@localhost:5432/interviewer_test"


def test_throwaway_url_is_a_new_database_on_the_same_server():
    url, name = throwaway_url(DEV, TEST)
    assert name.startswith("interviewer_sim_") and url.endswith("/" + name)
    assert "localhost:5432" in url


def test_refuses_the_dev_database():
    with pytest.raises(SimulationRefused):
        check_not_dev(DEV, DEV)
    with pytest.raises(SimulationRefused):  # the test URL is where the server comes from
        throwaway_url(DEV, DEV)
    check_not_dev(DEV.replace("/interviewer", "/interviewer_sim_ab12"), DEV)


async def test_word_embedder_is_deterministic_and_related_texts_are_closer():
    e = WordEmbedder()
    a, b, c = await e.embed(["spark pipelines airflow", "airflow spark jobs", "nursing ward care"])
    assert a == (await e.embed(["spark pipelines airflow"]))[0]
    dot = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731
    assert dot(a, b) > dot(a, c)


def test_report_has_every_section_and_names_the_embedder():
    from uuid import uuid4

    from app.roles.schemas import Requirement, RoleCard
    from app.simulate.judge import ConversationLine
    from app.simulate.runner import MatchResult, RoleInfo, RunResult, render_report
    from app.simulate.sheet import load_persona

    card = RoleCard(
        title="Data Engineer", title_variants=[], seniority="Senior", min_years=5,
        location="Remote", work_model="remote",
        must_haves=[Requirement(label="Spark", description="d", recognize_by=["Spark"])],
        nice_to_haves=[], exclusions=[], relevant_experience_keywords=[], pay_min=1, pay_max=2,
        public_summary="s",
    )  # fmt: skip
    result = RunResult(
        persona=load_persona("data_engineer"), embedder="word-based",
        roles=[RoleInfo("data_engineer", uuid4(), "Data Engineer", "Kestrel Outdoor Co.", card)],
        conversation=[ConversationLine(1, "interviewer", "Hi, I'm an AI interviewer.", "opening")],
        matches=[MatchResult("data_engineer", "Data Engineer", 4, 1, "sum", "within", True, False,
                             ["Confirm: x"], [dict(label="Spark", kind="must", verdict="met",
                                                    quote="q", source="resume", turn_n=None,
                                                    text="Spark")])],
    )  # fmt: skip
    text = render_report(result)
    for part in ("embedder: word-based", "TRANSCRIPT", "MATCHES", "FLAGS", "AGAINST THE SHEET",
                 "RESULT", "cost:", "verify: Confirm: x"):  # fmt: skip
        assert part in text


# --- the measure for rows of "have you ever" questions ---

TALK = [
    ("interviewer", "What do you do?"), ("candidate", "I build pipelines."),
    ("interviewer", "Have you run clusters?"), ("candidate", "No, I have not."),
    ("interviewer", "Have you managed people?"), ("candidate", "Never, sorry."),
    ("interviewer", "What broke last week?"), ("candidate", "A late file."),
    ("interviewer", "Any Terraform?"), ("candidate", "No."),
]  # fmt: skip


async def test_plain_nos_are_counted_with_the_longest_run():
    llm = FakeLLM([PlainNos(numbers=[2, 3, 5, 9, 3])])  # 9 does not exist, 3 is there twice
    nos = await count_plain_nos(TALK, llm)
    assert (nos.count, nos.answers, nos.longest_run, nos.lines) == (3, 5, 2, [4, 6, 10])
    call = llm.calls[0]
    assert call["purpose"] in GROUPS and GROUPS[call["purpose"]] == "player"
    assert "2. Question: Have you run clusters?" in call["messages"][0]["content"]


async def test_a_failed_count_does_not_lose_the_run():
    assert await count_plain_nos(TALK, FakeLLM([LLMError("x")])) is None


def test_errors_in_our_own_code_are_shown_in_the_report():
    """The engine keeps a call going after one, so a run would otherwise look clean."""
    log = logging.getLogger("app.interview.engine")
    with engine_logged() as seen:
        log.warning("second try in depth (digging): used")
        log.warning("interview turn fell back: no reply")
        log.info("report")
        try:
            raise KeyError("by_id")
        except KeyError:
            log.exception("interview turn fell back: an error in our own code")
    assert len(seen.retries) == 1
    assert len(seen.fallbacks) == 2 and "KeyError" in seen.fallbacks[1]
