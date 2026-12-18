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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one hundred and five", (105000, 105000)),
        ("a hundred and five thousand", (105000, 105000)),
        ("two hundred five thousand", (205000, 205000)),
        ("two oh five", None),
        ("one eighty", (180000, 180000)),
        ("one eighty five thousand", (185000, 185000)),
        ("I'd say somewhere around one sixty", (160000, 160000)),
        ("probably one seventy or one eighty", (170000, 180000)),
        ("one seventy to one ninety", (170000, 190000)),
        ("between one seventy and one ninety", (170000, 190000)),
        ("anywhere from 170 to 190k", (170000, 190000)),
        ("$170,000 - $190,000", (170000, 190000)),
        ("170k-190k", (170000, 190000)),
        ("170 through 190", (170000, 190000)),
        ("ideally 185 thousand dollars", (185000, 185000)),
        ("185,000 dollars a year", (185000, 185000)),
        ("one fifty five", (155000, 155000)),
        ("a hundred sixty five k", (165000, 165000)),
        ("two twenty", (220000, 220000)),
        ("about two fifty, give or take", (250000, 250000)),
        ("one ninety-five", (195000, 195000)),
        ("I'm hoping for around 195k base", (195000, 195000)),
        ("somewhere in the neighborhood of 175", (175000, 175000)),
        ("ninety five thousand", (95000, 95000)),
    ],
)
def test_parse_pay_natural_wording(text, expected):
    assert parse_pay(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "My salary is 150k and I want 180k",  # current and wanted: never 150 to 180
        "Actually no, make that 200",  # a correction
        "Sorry, I meant 190",
        "Not 150, more like 180",  # a rejected figure
        "I won't go below 180",  # a floor, not a range
        "No more than 150",
        "At least 180 plus bonus",
        "170 base and a 20 percent bonus",
        "150 plus equity",
        "180 with stock options",
        "£80,000",
        "about 90 thousand pounds",
        "€95k",
        "95k euros",
        "190 to 200 to 210",
        "one seventy, one eighty, one ninety",
        "depends, ask me later",
        "2026",
        "five thousand",
        "I'd want 150 if it's remote and 180 if it's onsite",
        "150 or 200 or 250",
        "190 and 200",  # an "and" is a range only after "between"
        "over 150",
        "up to 200",
    ],
)
def test_parse_pay_unknown(text):
    assert parse_pay(text) is None


def test_pay_answer_is_read_from_our_question_only():
    from app.matching.pay import stated_pay

    turns = [
        (1, "interviewer", "What pay are you hoping for in your next role?"),
        (2, "candidate", "Around one ninety."),
        (3, "interviewer", "How is your pay split across bonus and base today?"),
        (4, "candidate", "Not sure, maybe 120."),
    ]
    assert stated_pay({}, turns) == "Around one ninety."
    assert stated_pay({"pay_expectation": "195k"}, turns) == "195k"
    assert stated_pay({"pay_expectation": "negotiable"}, turns) == "Around one ninety."
    assert stated_pay({}, turns[2:]) is None
    other = [(1, "interviewer", "Tell me about your pay at the last job."), (2, "candidate", "170")]
    assert stated_pay({}, other) is None
