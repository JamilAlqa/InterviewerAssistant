from datetime import date

import pytest

from app.candidates.schemas import CandidateProfile, Job
from app.matching.experience import experience, jobs_as_dicts
from app.matching.location import location_fit


@pytest.mark.parametrize(
    ("stated", "role_location", "work_model", "fit"),
    [
        ("Denver, CO", "United States", "remote", True),
        ("I'm in Denver, remote is best", "United States", "remote, occasional travel", True),
        ("Denver, CO", "Chicago, IL", "remote", True),
        ("Denver, CO", "Chicago, IL", "hybrid", None),  # two US cities say nothing about distance
        ("Chicago, IL", "Chicago, IL", "hybrid", True),
        ("Denver, CO", "London, UK", "onsite", False),
        ("London, UK", "United States", "remote", False),
        ("Toronto, Canada", "London, UK", "onsite", None),  # two places abroad: not compared
        ("remote", "United States", "remote", None),
        (None, "United States", "remote", None),
        ("Denver, CO", "somewhere", "not stated", None),
        ("Not New York, I'm in Dallas", "New York, NY", "onsite", None),
        ("I'm in Dallas, not New York", "New York, NY", "onsite", None),
        ("I live in New Jersey but can relocate to New York", "New York, NY", "onsite", None),
        ("I'm in New York, NY", "New York, NY", "onsite", True),
        ("Brooklyn, New York", "New York, NY", "hybrid", True),
        ("Dallas, TX, willing to move to New York", "New York, NY", "hybrid", None),
        ("Dallas, remote only", "New York, NY", "onsite", False),
        ("New York, remote only", "New York, NY", "onsite", False),
        ("I only want fully remote work, I'm in Dallas", "New York, NY", "hybrid", False),
        ("Dallas, remote only", "United States", "remote", True),
        ("Dallas, remote is best but hybrid is fine", "New York, NY", "hybrid", None),
        ("Not in the US, I'm in Toronto", "United States", "remote", False),
    ],
)
def test_location_fit(stated, role_location, work_model, fit):
    assert location_fit(stated, role_location, work_model) is fit


def prof(*jobs):
    return CandidateProfile(name="A", email=None, location=None, headline=None, jobs=list(jobs),
                            skills=[], education=[])  # fmt: skip


def test_present_for_current_jobs_and_unknown_dates_left_out():
    jobs = [Job(title="Data Engineer", company="A", start="2021-01", end=None, summary="spark"),
            Job(title="Data Engineer", company="B", start="2018-01", end="2020-12", summary="dbt"),
            Job(title="Engineer", company="C", start="", end="2019-01", summary=""),
            Job(title="Engineer", company="D", start="2015-01", end="", summary=""),
            Job(title="Engineer", company="E", start="2017-13", end="2018-01", summary=""),
            Job(title="Engineer", company="F", start="2020-05", end="2019-01", summary=""),
            ]  # fmt: skip
    kept, left_out = jobs_as_dicts(prof(*jobs))
    assert [j["start"] for j in kept] == ["2021-01", "2018-01"]
    assert kept[0]["end"] == "present" and left_out == 4
    exp = experience(prof(*jobs), ["spark"], date(2026, 12, 18))
    assert exp.total == 9.0  # 2018-01..2020-12 is 3.0 years and 2021-01..2026-12 is 6.0
    assert exp.matching == 6.0 and exp.left_out == 4


def test_no_keywords_means_no_matching_years():
    assert experience(prof(), [], date(2026, 12, 18)).matching is None
