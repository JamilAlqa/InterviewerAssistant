"""Which half of the location is missing."""

import pytest

from app.interview.facts import missing_location_part


@pytest.mark.parametrize(
    ("fact", "missing"),
    [
        ("Denver, remote is best but hybrid is fine", None),
        ("Chicago; remote or hybrid", None),
        ("Based in Austin, three days in the office", None),
        ("lives near the coast, work from home", None),
        ("Remote, anywhere in the US", None),
        ("Columbus, open to anything", None),
        ("Toronto, would relocate to New York, in person", None),
        ("Denver", "setup"),
        ("Based in Raleigh, NC", "setup"),
        ("remote", "place"),
        ("Fully remote only", "place"),
        ("Prefers hybrid, three days a week", "place"),
        ("Wants remote work", "place"),
    ],
)
def test_missing_location_part(fact, missing):
    assert missing_location_part(fact) == missing
