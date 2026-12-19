"""Two opening topics read by code: whether work authorization was answered, and which half of the
location is missing."""

import pytest

from app.interview.facts import missing_location_part, read_authorization


@pytest.mark.parametrize(
    ("answer", "read"),
    [
        ("I'm on O P T right now so I'd need it later on.", "answered"),
        ("No I would need sponsorship", "answered"),
        ("I'm not sure I'd need sponsorship.", "answered"),
        ("I was born here.", "answered"),
        ("Yes, and no.", "half"),
        ("Yes and no, I'm authorized but I'd need sponsorship later.", "answered"),
        ("How does sponsorship work with you?", None),
        ("I'm not sure what you mean by sponsorship", None),
        ("I'd rather talk about the job first.", None),
        ("Mostly Spark and Airflow.", None),
        ("", None),
    ],
)
def test_read_authorization_tells_only_whether_it_was_answered(answer, read):
    assert read_authorization(answer) == read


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
