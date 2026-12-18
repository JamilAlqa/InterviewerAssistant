"""Protected topics are taken out of stored text; ordinary work language stays."""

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
