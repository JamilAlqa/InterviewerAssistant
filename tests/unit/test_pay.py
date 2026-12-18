import pytest

from app.matching.pay import pay_fit, supported_amounts


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        ("one ninety five", [195]),
        ("one ninety-five", [195]),
        ("195", [195]),
        ("195k", [195]),
        ("$195,000", [195]),
        ("187.5k", [187.5]),
        ("around 190 to 200", [190, 200]),
        ("190-200k", [190, 200]),
        ("a hundred and eighty thousand", [180]),
        ("a hundred eighty grand", [180]),
        ("two hundred", [200]),
        ("two ten", [210]),
        ("ninety five thousand", [95]),
        ("ninety", [90]),
        ("one hundred and five", [105]),
        ("one oh five", [105]),
        ("two hundred five thousand", [205]),
        ("a buck eighty", [180]),
        ("one 95", [195]),
        ("the low one-eighties", [180]),
        ("low 200s", [200]),
        ("ninety to one twenty", [90, 120]),
        ("between ninety and one ten", [90, 110]),
        ("eighty to ninety thousand", [80, 90]),
        ("two to two fifty", [200, 250]),
        ("one seventy to eighty thousand", [170, 180]),
        ("170 to 80", [170, 180]),
        ("one eighty to eighty five", [180, 185]),
        ("one seventy or eighty", [170, 180]),
    ],
)
def test_amounts_the_words_support(text, amounts):
    assert {int(a * 1000) for a in amounts} <= supported_amounts(text)


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("one ninety five", 190),  # a number is read to its end
        ("one ninety five", 95),
        ("a hundred and eighty", 100),
        ("195", 190),
        ("one seventy, with a team of eighty", 180),  # not joined as a range
        ("twenty five percent", 25),
        ("25%", 25),
        ("depends on the role", 100),
        ("", 100),
    ],
)
def test_amounts_the_words_do_not_support(text, amount):
    assert amount * 1000 not in supported_amounts(text)


@pytest.mark.parametrize(
    ("pay", "lo", "hi", "fit"),
    [
        ((195, 195), 170, 210, "within"),
        ((195, 195), 170, 190, "above"),
        ((150, 150), 170, 190, "below"),
        ((190, 220), 170, 200, "within"),  # ranges that overlap are within
        ((200, 220), 170, 200, "within"),  # touching counts
        ((201, 220), 170, 200, "above"),  # even the low end is over the role's top
        ((120, 169), 170, 200, "below"),  # even the high end is under the role's bottom
        ((195, 195), None, 210, "within"),
        ((250, 250), None, 210, "above"),
        ((150, 150), 170, None, "below"),
        ((500, 500), 170, None, "within"),
        ((180, None), 200, 220, "within"),  # "at least 180"
        ((230, None), 200, 220, "above"),
        ((None, 180), 200, 220, "below"),  # "up to 180"
        ((195, 195), None, None, "unknown"),
        (None, 170, 210, "unknown"),
    ],
)
def test_pay_fit(pay, lo, hi, fit):
    k = lambda v: None if v is None else v * 1000  # noqa: E731
    assert pay_fit(pay and (k(pay[0]), k(pay[1])), k(lo), k(hi)) == fit
