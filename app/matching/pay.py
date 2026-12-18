"""Amounts of pay in spoken or written words, and how an expectation sits against a role's range.

Pure functions. The model reads what the candidate hopes to earn (app.matching.answers); code only
checks that the words it quotes really hold those amounts, and compares them.
"""

import re
from typing import Literal

PayFit = Literal["within", "above", "below", "unknown"]
PayRange = tuple[int | None, int | None]  # yearly dollars; None is an open end ("at least 180")

_DIGITS = dict(
    zip("one two three four five six seven eight nine".split(), range(1, 10), strict=True)
) | {"a": 1, "buck": 1}  # "a hundred", "a buck eighty"
_TEENS = dict(
    zip("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        range(10, 20), strict=True)
)  # fmt: skip
_TENS = dict(
    zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10),
        strict=True)
)  # fmt: skip
_TENS |= {w[:-1] + "ies": n for w, n in _TENS.items()}  # "the low one-eighties"
_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[a-z]+|%")
_THOUSAND = {"k", "thousand", "grand"}
_JOINERS = {"to", "or", "and", "through"}
MIN_PAY, MAX_PAY = 20_000, 1_000_000


def _below_100(tokens: list[str], i: int) -> tuple[float, int] | None:
    """A number from 1 to 99 at tokens[i:], in words or digits, and where it ends."""
    t = tokens[i] if i < len(tokens) else ""
    if t in _TENS:
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        unit = _DIGITS.get(nxt, 0) if nxt != "a" else 0
        return _TENS[t] + unit, i + (2 if unit else 1)
    if t in _TEENS:
        return _TEENS[t], i + 1
    if t in _DIGITS and t != "a":
        return _DIGITS[t], i + 1
    if t.isdigit() and 0 < int(t) < 100:
        return int(t), i + 1
    return None


def _number(tokens: list[str], i: int) -> tuple[float, int] | None:
    """The longest number at tokens[i:] as it is said ("one ninety five" is 195), and its end."""
    t = tokens[i]
    digit = _DIGITS.get(t) or (int(t) if re.fullmatch("[1-9]", t) else None)
    nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
    if digit and nxt == "hundred":  # "a hundred and eighty"
        j = i + 2
        rest = _below_100(tokens, j + 1 if tokens[j : j + 1] == ["and"] else j)
        return (digit * 100 + rest[0], rest[1]) if rest else (digit * 100, j)
    if digit:
        rest = _below_100(tokens, i + 2 if nxt in ("oh", "o") else i + 1)
        if rest and (rest[0] >= 10 or nxt in ("oh", "o")):  # "one ninety five", "one oh five"
            return digit * 100 + rest[0], rest[1]
    if t[0].isdigit():
        return float(t.replace(",", "")), i + 1
    return None if t == "a" else _below_100(tokens, i)


def supported_amounts(text: str) -> set[int]:
    """Every yearly dollar amount the words could stand for.

    A number under 1,000 is in thousands, as people say pay. Two readings are added because they
    are how ranges are spoken: "two to two fifty" starts at 200, and the second number of "one
    seventy to eighty" is 180 (80 is kept too). Percentages are not amounts.
    """
    low = text.lower()
    tokens = _TOKEN.findall(re.sub(r"(?<=\d)(?=[a-z])", " ", low))
    found: set[int] = set()
    previous: tuple[float, int] | None = None  # the last amount and where it ended
    i = 0
    while i < len(tokens):
        read = _number(tokens, i)
        if read is None:
            i += 1
            continue
        value, end = read
        after = tokens[end] if end < len(tokens) else ""
        if after in ("%", "percent"):
            i, previous = end + 1, None
            continue
        if after in _THOUSAND:
            value, end = value * 1000, end + 1
            values = [value]
        elif value < 1000:
            values = [value * 1000] + ([value * 100_000] if value < 10 else [])
        else:
            values = [value]
        if previous and values[0] < 100_000 <= previous[0]:
            gap = tokens[previous[1] : i]
            if not gap or (len(gap) == 1 and gap[0] in _JOINERS):
                values.append(previous[0] // 100_000 * 100_000 + values[0])
        found |= {int(v) for v in values if MIN_PAY <= v <= MAX_PAY}
        previous, i = (values[-1], end), end
    return found


def pay_fit(pay: PayRange | None, role_min: int | None, role_max: int | None) -> PayFit:
    """How the stated expectation sits against the role's range.

    The rule: ranges that overlap at all are "within", and a single figure is a range of one point.
    "above" only when even the low end of what they said is over the role's top, "below" only when
    even the high end is under the role's bottom. An open end of either range rules nothing out.
    No amount, or no range on the role, is "unknown".
    """
    if pay is None or (role_min is None and role_max is None):
        return "unknown"
    low, high = pay
    if role_max is not None and low is not None and low > role_max:
        return "above"
    if role_min is not None and high is not None and high < role_min:
        return "below"
    return "within"
