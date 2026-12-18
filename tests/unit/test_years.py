from datetime import date

from app.matching.years import total_years, years_matching

# Inline equivalent of the jobs parsed from tests/fixtures/profile_jane_example.txt
# (the source test parsed that PDF-layout fixture; the parsing is not carried over).
JOBS = [
    {
        "company": "Acme Data",
        "title": "Senior Data Engineer",
        "start": "2023-03",
        "end": "present",
        "location": "Chicago, Illinois, United States",
        "text": "- Built dbt models on Snowflake & orchestrated with Airflow.",
    },
    {
        "company": "Acme Data",
        "title": "Data Engineer",
        "start": "2021-03",
        "end": "2023-02",
        "location": "Chicago, Illinois",
        "text": "- Migrated pipelines to Snowflake.",
    },
    {
        "company": "Beta Analytics",
        "title": "Data Engineer",
        "start": "2018-06",
        "end": "2021-06",
        "location": "Evanston, Illinois",
        "text": "- Python ETL pipelines.",
    },
    {
        "company": "Gamma Retail",
        "title": "Store Associate",
        "start": "2015-01",
        "end": "2017-12",
        "location": "",
        "text": "",
    },
]
TODAY = date(2026, 11, 28)


def test_total_years_merges_overlap():
    # 2018-06..2026-11 (overlaps merged) = 102 months, plus 2015-01..2017-12 = 36 months
    assert total_years(JOBS, TODAY) == 11.5


def test_years_matching_counts_only_relevant_jobs():
    assert years_matching(JOBS, ["data engineer"], TODAY) == 8.5
