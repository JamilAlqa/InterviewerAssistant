from datetime import date

import pytest

from app.candidates.schemas import CandidateProfile, Job
from app.matching.experience import experience, jobs_as_dicts
from app.matching.location import StatedLocation, location_fit


def at(city="", state="", country="", **kw):
    return StatedLocation(city=city, state=state, country=country, **kw)


REMOTE_ONLY = dict(onsite="no", hybrid="no", remote="yes")


@pytest.mark.parametrize(
    ("stated", "role_location", "work_model", "fit"),
    [
        (at("Denver", "CO"), "United States", "remote", True),
        (at("Denver"), "United States", "remote, occasional travel", True),
        (at("Denver", "CO"), "Chicago, IL", "remote", True),
        (at("Denver", "CO"), "Chicago, IL", "hybrid", None),  # nothing about the distance
        (at("Chicago", "IL"), "Chicago, IL", "hybrid", True),
        (at("chicago"), "Chicago, IL", "on-site", True),
        (at("Denver", "CO"), "London, UK", "onsite", False),
        (at("London", country="UK"), "United States", "remote", False),
        (at("London"), "United States", "remote", False),
        (at("Toronto", country="Canada"), "London, UK", "onsite", None),  # two places abroad
        (at("London", relocation="places", relocate_to=("New York",)), "New York, NY", "onsite",
         None),
        (at(), "United States", "remote", None),
        (None, "United States", "remote", None),
        (at("Denver", "CO"), "somewhere", "not stated", None),
        (at("Dallas"), "New York, NY", "onsite", None),
        (at(state="New Jersey", relocation="places", relocate_to=("New York",)), "New York, NY",
         "onsite", None),
        (at(state="NJ"), "United States", "remote", True),
        (at("New York", "NY"), "New York, NY", "onsite", True),
        (at("New York City"), "New York, NY", "onsite", True),
        (at("NYC"), "New York, NY", "onsite", True),
        (at("Brooklyn", "New York"), "New York, NY", "hybrid", True),
        (at("Portland", "Maine"), "Portland, OR", "onsite", None),  # the same name elsewhere
        (at("Portland", "Oregon"), "Portland, OR", "onsite", True),
        (at("Dallas", **REMOTE_ONLY), "New York, NY", "onsite", False),
        (at("New York", **REMOTE_ONLY), "New York, NY", "onsite", False),
        (at("Dallas", **REMOTE_ONLY), "New York, NY", "hybrid", False),
        (at("Dallas", **REMOTE_ONLY), "United States", "remote", True),
        (at("Dallas", hybrid="yes", remote="yes"), "New York, NY", "hybrid", None),
        (at("New York", onsite="no", hybrid="yes"), "New York, NY", "hybrid or onsite", True),
        (at("New York", remote="no"), "New York, NY", "onsite", True),
        (at("New York", onsite="yes", remote="no"), "United States", "remote", False),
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
