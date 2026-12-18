"""Pay the candidate hopes for, read from what they said, and how it sits against a role's range.

Pure functions. Amounts are yearly US dollars. Spoken forms work ("one ninety five", "a hundred and
eighty thousand", "two hundred"); so do "195", "195k", "$195,000" and ranges. Anything that is not
clearly a yearly amount gives None: hourly, daily or monthly rates, three or more amounts, and
numbers that are not money. Pay the candidate earns now or earned before is cut out first by the
same check the interview uses (app.interview.protected), so it is never read as an expectation.
"""

import re
from typing import Literal

from app.interview.protected import remove_protected

PayFit = Literal["within", "above", "below", "unknown"]

_DIGITS = dict(
    zip("one two three four five six seven eight nine".split(), range(1, 10), strict=True)
)
_TEENS = dict(
    zip("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        range(10, 20), strict=True)
)  # fmt: skip
_TENS = dict(
    zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10),
        strict=True)
)  # fmt: skip
_TOKEN = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?|[a-z]+")
# Directly after a number: it counts something else than money.
_NOT_MONEY = {
    "day", "days", "week", "weeks", "month", "months", "year", "years", "yr", "yrs", "minute",
    "minutes", "people", "engineers", "percent", "projects", "teams",
}  # fmt: skip
_PERIOD = {"hour", "hourly", "hr", "hrs", "monthly", "weekly", "daily"}
_PERIOD_AFTER = {"hour", "hr", "month", "week", "day"}  # "a month", "per hour"
MIN_PAY, MAX_PAY = 20_000, 1_000_000


def _below_100(tokens: list[str], i: int) -> tuple[int, int]:
    """A number under 100 spoken at tokens[i:], and where it ends. (0, i) if there is none."""
    t = tokens[i] if i < len(tokens) else ""
    if t in _TEENS:
        return _TEENS[t], i + 1
    if t in _TENS:
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        return _TENS[t] + _DIGITS.get(nxt, 0), i + (2 if nxt in _DIGITS else 1)
    return 0, i


def _spoken(tokens: list[str], i: int) -> tuple[int, int, bool] | None:
    """A spoken amount at tokens[i:] as (value, end, said_thousand), or None."""
    t = tokens[i]
    nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
    value, j = 0, i
    if (t in _DIGITS or t == "a") and nxt == "hundred":  # "a hundred and eighty"
        value, j = (1 if t == "a" else _DIGITS[t]) * 100, i + 2
        k = j + 1 if j < len(tokens) and tokens[j] == "and" else j
        rest, end = _below_100(tokens, k)
        if rest:
            value, j = value + rest, end
    elif t in _DIGITS and (nxt in _TENS or nxt in _TEENS):  # "one ninety five"
        rest, j = _below_100(tokens, i + 1)
        value = _DIGITS[t] * 100 + rest
    elif t in _TENS or t in _TEENS:  # "ninety five thousand": only with "thousand" or "k"
        rest, j = _below_100(tokens, i)
        if j >= len(tokens) or tokens[j] not in ("thousand", "k"):
            return None
        value = rest
    else:
        return None
    said = j < len(tokens) and tokens[j] in ("thousand", "k")
    return value * (1000 if said else 1), j + (1 if said else 0), said


def _period_follows(tokens: list[str], end: int) -> bool:
    window = tokens[end : end + 3]
    if any(w in _PERIOD for w in window):
        return True
    return any(
        w in ("a", "an", "per") and k + 1 < len(window) and window[k + 1] in _PERIOD_AFTER
        for k, w in enumerate(window)
    )


def parse_pay(text: str) -> tuple[int, int] | None:
    """(low, high) yearly dollars the text asks for, or None if it is not clear.

    A number under 1,000 is read as thousands ("195" is $195,000). Two amounts are a range; one is
    a single figure (low equals high); none, three or more, or any hourly, daily or monthly
    figure give None.
    """
    tokens = _TOKEN.findall(remove_protected(text).lower().replace("-", " "))
    amounts: list[float] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        value: float | None = None
        end = i + 1
        if t[0] in "$0123456789":
            if t.endswith("%"):
                i += 1
                continue
            value = float(t.lstrip("$").replace(",", ""))
            nxt = tokens[end] if end < len(tokens) else ""
            if nxt in ("k", "thousand") and value != 401:  # not a 401k plan
                value *= 1000
                end += 1
            elif nxt in _NOT_MONEY or nxt == "k":
                i = end
                continue
        else:
            spoken = _spoken(tokens, i)
            if spoken:
                value, end = spoken[0], spoken[1]
                if end < len(tokens) and tokens[end] in _NOT_MONEY:
                    i = end
                    continue
        if value is not None:
            if _period_follows(tokens, end):
                return None  # hourly, daily or monthly: not a yearly figure
            if value < 1000:
                value *= 1000
            if MIN_PAY <= value <= MAX_PAY:
                amounts.append(value)
        i = end
    if not 1 <= len(amounts) <= 2:
        return None
    return int(min(amounts)), int(max(amounts))


def pay_fit(
    stated: str | None, role_min: int | None, role_max: int | None
) -> PayFit:
    """How the stated expectation sits against the role's range.

    The rule: ranges that overlap at all are "within", and a single figure is a range of one point.
    "above" only when even the low end of what they said is over the role's top, "below" only when
    even the high end is under the role's bottom. A role with one bound is compared on that bound
    only. No readable amount, or no range on the role, is "unknown". Current pay is never used.
    """
    if not stated or (role_min is None and role_max is None):
        return "unknown"
    pay = parse_pay(stated)
    if pay is None:
        return "unknown"
    low, high = pay
    if role_max is not None and low > role_max:
        return "above"
    if role_min is not None and high < role_min:
        return "below"
    return "within"
