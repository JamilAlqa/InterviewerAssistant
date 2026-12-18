"""Protected topics are taken out of stored text; ordinary work language stays."""

import time

import pytest

from app.interview.protected import mentions_protected, remove_protected


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("closer to users; balance after second child", "closer to users"),
        ("remote because of two kids", "remote"),
        ("remote, has a newborn at home", "remote"),
        ("around 195, makes 170 now", "around 195"),
        ("makes one seventy now and hoping for one ninety five", "hoping for one ninety five"),
        ("hoping for 195, up from 170", "hoping for 195"),
        ("currently at $170k, wants $195k", "wants $195k"),
        ("US citizen, no sponsorship needed", "no sponsorship needed"),
        ("authorized to work in the US (green card)", "authorized to work in the US"),
        ("authorized to work as a US citizen", "authorized to work"),
        ("Leads a team. Has two kids. Based in Denver.", "Leads a team. Based in Denver."),
        ("Based in Denver. Is married.", "Based in Denver."),
        ("US citizen and needs no sponsorship", "needs no sponsorship"),
        ("authorized as a citizen and able to start in May", "authorized and able to start in May"),
        ("fully remote since they have kids, hybrid is fine", "fully remote, hybrid is fine"),
        ("one ninety five, currently at one seventy", "one ninety five"),
        ("$195,000 base; earns $170,000 today", "$195,000 base"),
        ("Denver, near their parents, remote or hybrid", "Denver, remote or hybrid"),
        ("data engineer; two kids and a dog; Denver", "data engineer; Denver"),
    ],
)  # fmt: skip
def test_only_the_offending_clause_goes(text, left):
    assert remove_protected(text) == left


@pytest.mark.parametrize(
    "text",
    [
        "balance after second child", "wants more family time", "wants to be near my family",
        "two kids", "recently married", "getting divorced", "on maternity leave", "pregnant",
        "caring for elderly parents", "their husband works in Denver", "a new parent",
        "is 52 years old", "in their late fifties", "close to retirement", "turning 60",
        "left for health reasons", "has a chronic illness", "recovering from surgery", "has ADHD",
        "has a disability", "legally blind", "I am disabled", "is Muslim",
        "needs Fridays off for religious reasons", "attends church", "is African American",
        "their ethnicity", "is Hispanic", "originally from Nigeria", "born in India",
        "an immigrant", "is Indian", "is a woman", "nonbinary", "is gay", "U.S. citizen",
        "dual citizenship", "green card holder", "permanent resident", "on an H-1B",
        "has an F-1 visa", "on OPT", "TN visa", "currently makes 170k", "current salary is 170",
        "earns $170,000", "made 150k at the last job", "was paid one sixty",
        "previous pay was 150", "currently one seventy", "170 now",
    ],
)  # fmt: skip
def test_protected_text_is_removed(text):
    assert mentions_protected(text)
    assert remove_protected(text) == ""


@pytest.mark.parametrize(
    "text",
    [
        "a family of models", "the Llama model family", "column families in HBase", "health tech",
        "moved health data to Spark", "data aging", "mature platform",
        "works at the parent company", "child process", "parent and child tables", "native apps",
        "cloud native", "race conditions", "disabled the job", "the old job is disabled",
        "a sister team", "children's hospital data", "citizen developer program",
        "citizen data science", "works at Visa on payments", "F1 score of 0.9", "L1 cache",
        "a 15-year-old codebase", "cluster health issues", "fixed data health problems",
        "black box testing", "white paper", "white-label product", "month over month (MoM) growth",
        "partner integrations", "their partner teams", "nonbinary classification",
        "cancer research platform", "a mental health app", "made 40 dashboards",
        "currently runs 150 pipelines", "made 20k rows a second possible", "hoping to make 195",
        "would like to earn $195k", "pay expectation is 195", "around one ninety five",
        "currently in Denver", "current role is data engineer", "current pay platform work",
        "needs visa sponsorship", "would need sponsorship",
        "authorized to work in the US, no sponsorship needed", "two weeks after an offer",
        "wants work-life balance", "ages old records out", "senior engineer", "master's degree",
        "gender classification model", "an opt-in flow", "accent color", "people management",
        "engaged with customers", "expecting an offer in March", "3 years of experience",
        "one-man team", "the single source of truth", "religiously tested", "singled out bugs",
        "moved from Postgres to Snowflake", "relocating from Boston", "team of ten now",
        "currently twenty pipelines", "expects 195 now", "hoping for one ninety five now",
        "supports family offices", "family medicine data", "worked with Christian on Spark",
        "diabetes research platform", "church management software",
        "data on citizens bank accounts", "the platform is 5 years old", "single parent company",
        "Johnson and Sons", "chain of custody", "baby steps", "as a man-in-the-middle proxy",
        "German translation models", "age groups in the report", "customer health scores",
        "available now", "",
    ],
)  # fmt: skip
def test_ordinary_work_language_is_untouched(text):
    assert not mentions_protected(text)
    assert remove_protected(text) == text


# Fix round 3: spoken contractions, work language around the sensitive words, pay phrasing.
_SPOKEN_PROTECTED = [
    "I'm 52 years old", "I'm 45", "she's 38 years old", "I\u2019m turning 40 next year",
    "I'm a 50 year old engineer", "I'm a woman", "I'm a woman in tech and want a supportive team",
    "I'm Black", "I'm Asian", "I'm Chinese", "I'm Indian by origin", "I'm a Christian",
    "I've got two kids at home", "we're expecting our second child in March", "she's pregnant",
    "he's married with a daughter", "they're Muslim", "I'm gay and my partner works in ML",
    "I'm a Black engineer who builds ML platforms", "My salary is 170k", "I'm at 170k",
    "I'm making 170k at Databricks", "she's on 180k now",
    "I'm in my forties and still love writing SQL", "I use they/them pronouns",
    "my pronouns are she/her", "I'm a single dad of two", "I'm on an H-1B and need a transfer",
    "I was born in Lagos", "I've been dealing with depression since last year",
    "I'm a green card holder", "I'm Hispanic and bilingual", "I'm a US citizen",
    "my wife and I moved to Austin", "I'm 38 and based in Denver",
    "I'm Muslim and need Fridays off for prayer", "she's had cancer and is back at work",
    "I'm a mom of two who loves dbt",
]
_SPOKEN_ORDINARY = [
    "I'm 45 minutes from the office", "I'm 100% remote",
    "I use gender-neutral naming in the data models and age buckets in the analytics",
    "I built a gender classifier for support tickets", "age buckets in the analytics",
    "race and ethnicity data pipelines for a hospital", "demographic data for census reports",
    "fairness testing across gender and race", "My salary expectation is 170k",
    "I'm looking at 170k", "I'm at around 170k for my next role",
    "I'm 100% focused on LLM evaluation", "I'm a black belt in Six Sigma",
    "I'm an Indian Institute of Technology graduate",
    "I'm turning the model over to the platform team",
    "I'm turning 20 notebooks into pipelines", "she's 20 minutes late to standup",
    "he's got a white paper on RAG", "I'm a white-box testing fan",
    "racial bias audits for hiring models", "gender pay gap analysis in HR data",
    "I work on German translation models", "the gender column is null for 30% of rows",
    "we're at 120 requests per second", "I've been on Snowflake for 8 years",
    "I'm on call this week",
    "I'm at 95 percent test coverage", "he's 15 minutes from the data center",
    "we're a family of five models in production", "My compensation expectations are flexible",
    "I'm at 170k lines of code in that repo", "the model's age distribution drifted",
    "I work on pronoun resolution in NLP", "she's an engineering manager",
    "I'm the only person on the data team who knows Airflow", "the codebase is 15 years old",
    "we're at Databricks now", "I'm Python-first and love dbt",
    "ethnicity and race features in the credit model audit",
]  # fmt: skip


@pytest.mark.parametrize("text", _SPOKEN_PROTECTED)
def test_spoken_protected_phrases_are_caught(text):
    assert mentions_protected(text)


@pytest.mark.parametrize("text", _SPOKEN_ORDINARY)
def test_spoken_work_phrases_are_kept(text):
    assert not mentions_protected(text)
    assert remove_protected(text) == text


def test_the_table_is_balanced_and_big_enough():
    assert len(_SPOKEN_PROTECTED) + len(_SPOKEN_ORDINARY) >= 60
    assert abs(len(_SPOKEN_PROTECTED) - len(_SPOKEN_ORDINARY)) <= 3


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("I'm a woman in tech and want a supportive team", "want a supportive team"),
        ("I'm 52 years old", ""),
        ("Based in Denver, I\u2019m 45 years old, open to hybrid",
         "Based in Denver, open to hybrid"),
        ("I'm at 170k, hoping for 200k", "hoping for 200k"),
        ("race and ethnicity data pipelines for a hospital",
         "race and ethnicity data pipelines for a hospital"),
        ("age and I'm a mother of two", ""),  # a bare "age" left behind does not read on its own
    ],
)  # fmt: skip
def test_contractions_are_judged_expanded_but_the_wording_stays(text, left):
    assert remove_protected(text) == left


def test_long_repetitive_input_is_fast():
    units = ("I'm a woman in tech and ", "age buckets and race and ", "I'm at 170k, ", "x " * 3)
    for unit in units:
        text = (unit * 4000)[:4000]
        best = min(_timed(remove_protected, text) for _ in range(3))
        assert best < 0.05, (unit, best)


def _timed(fn, arg):
    start = time.perf_counter()
    fn(arg)
    return time.perf_counter() - start
