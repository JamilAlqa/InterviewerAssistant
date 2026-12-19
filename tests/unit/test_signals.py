import pytest

from app.matching.signals import is_us_location


@pytest.mark.parametrize(
    "loc,expected",
    [
        ("Miami-Fort Lauderdale Area", True),
        ("Chicago, Illinois, United States", True),
        ("Austin, TX", True),
        ("United States", True),
        ("Greater Seattle Area", True),
        ("Dallas-Fort Worth Metroplex", True),
        ("New York City Metropolitan Area", True),
        ("San Francisco Bay Area", True),
        ("Toronto, Ontario, Canada", False),
        ("Bengaluru, Karnataka, India", False),
        ("Málaga, Andalusia, Spain", False),
        ("Poland", False),
        ("Abu Dhabi Emirate, United Arab Emirates", False),
        ("Greater London Area", False),
        ("", None),
        ("Remote", None),
    ],
)
def test_is_us_location(loc, expected):
    assert is_us_location(loc) is expected
