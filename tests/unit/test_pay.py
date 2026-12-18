import pytest

from app.matching.pay import parse_pay, pay_fit


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one ninety five", (195000, 195000)),
        ("195", (195000, 195000)),
        ("195k", (195000, 195000)),
        ("$195,000", (195000, 195000)),
        ("$195K a year", (195000, 195000)),
        ("around 190 to 200", (190000, 200000)),
        ("190-200k", (190000, 200000)),
        ("between 190 and 200 thousand", (190000, 200000)),
        ("a hundred and eighty thousand", (180000, 180000)),
        ("two hundred", (200000, 200000)),
        ("two ten", (210000, 210000)),
        ("ninety five thousand", (95000, 95000)),
        ("one fifty to one seventy five", (150000, 175000)),
        ("a hundred fifty k", (150000, 150000)),
        ("I'm hoping for something like one ninety five, flexible", (195000, 195000)),
    ],
)
def test_parse_pay(text, expected):
    assert parse_pay(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "depends on the role",
        "$85 an hour",
        "85/hr",
        "about 60 per hour",
        "I can start in 30 days",
        "ten years",
        "ninety",
        "100, 150, 200 depending",  # three amounts: unclear
        "twelve thousand a month",
    ],
)
def test_parse_pay_unclear(text):
    assert parse_pay(text) is None


def test_parse_pay_ignores_what_they_earn_now():
    assert parse_pay("I make one seventy now, and I'm hoping for around one ninety five.") == (
        195000,
        195000,
    )
    assert parse_pay("I make one seventy now.") is None


@pytest.mark.parametrize(
    ("text", "lo", "hi", "fit"),
    [
        ("195", 170000, 210000, "within"),
        ("195", 170000, 190000, "above"),
        ("150", 170000, 190000, "below"),
        ("190 to 220", 170000, 200000, "within"),  # ranges that overlap are within
        ("200 to 220", 170000, 200000, "within"),  # touching counts
        ("201 to 220", 170000, 200000, "above"),  # even the low end is over the role's top
        ("120 to 169", 170000, 200000, "below"),  # even the high end is under the role's bottom
        ("195", None, 210000, "within"),
        ("250", None, 210000, "above"),
        ("150", 170000, None, "below"),
        ("500", 170000, None, "within"),
        ("195", None, None, "unknown"),
        ("depends", 170000, 210000, "unknown"),
        ("$80 an hour", 170000, 210000, "unknown"),
        (None, 170000, 210000, "unknown"),
    ],
)
def test_pay_fit(text, lo, hi, fit):
    assert pay_fit(text, lo, hi) == fit
