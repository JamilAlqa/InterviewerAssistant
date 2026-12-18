"""Pay the candidate hopes for, read from what they said, and how it sits against a role's range.

Pure functions. Amounts are yearly US dollars. Spoken forms work ("one ninety five", "a hundred and
eighty thousand", "two hundred five thousand"); so do "195", "195k", "$195,000" and ranges.

Only two things are read: one amount, or two amounts joined as a range ("190 to 200", "between 190
and 200", "190-200", "190 or 200"). Everything else is None, because a wrong figure is worse than
none: hourly, daily or monthly rates, other currencies, bonus or equity, corrections, rejected
figures, "at least" or "under" (a floor or a ceiling is not an expectation), three or more amounts,
two amounts that are not joined as a range, and numbers that are not money. Pay the candidate
earns now is cut out first by the check the interview already uses (app.interview.protected).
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
    "minutes", "people", "engineers", "percent", "projects", "teams", "offers", "interviews",
    "companies", "roles", "jobs", "times", "reports",
}  # fmt: skip
_PERIOD = {"hour", "hourly", "hr", "hrs", "monthly", "weekly", "daily"}
_PERIOD_AFTER = {"hour", "hr", "month", "week", "day"}  # "a month", "per hour"
_CURRENCY = re.compile(
    r"[£€¥₹]|\b(?:pounds?|euros?|gbp|eur|cad|aud|rupees?|pesos?|yen|francs?|canadian|australian)\b"
)
_NOT_AN_EXPECTATION = re.compile(
    r"\b(?:bonus|equity|stock|rsus?|options?|commission|signing|relocation|benefits|plus|on top|"
    r"total comp|actually|sorry|i meant|i mean|make that|scratch that|rather|correction|oops|"
    r"instead|no wait|wait|below|under|over|above|less than|more than|up to|at most|at least|"
    r"minimum|min|maximum|max|no more|no less|floor|ceiling|cap|starting at|upwards|and up|"
    r"or more|or less)\b"
)
_NEGATORS = {"not", "no", "never", "nope", "nothing", "t"}
_JOINERS = {"-", "–", "—", "to", "through", "thru", "or", "/"}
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


def _spoken(tokens: list[str], i: int) -> tuple[int, int] | None:
    """A spoken amount at tokens[i:] as (value, end), or None. `value` is in thousands unless the
    speaker said "thousand" or "k" (then it is in dollars)."""
    t = tokens[i]
    nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
    value, j = 0, i
    if (t in _DIGITS or t == "a") and nxt == "hundred":  # "a hundred and eighty"
        value, j = (1 if t == "a" else _DIGITS[t]) * 100, i + 2
        k = j + 1 if j < len(tokens) and tokens[j] == "and" else j
        rest, end = _below_100(tokens, k)
        if not rest and k < len(tokens) and tokens[k] in _DIGITS:
            rest, end = _DIGITS[tokens[k]], k + 1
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
    return value * (1000 if said else 1), j + (1 if said else 0)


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

    A number under 1,000 is read as thousands ("195" is $195,000). One amount is a range of one
    point (low equals high). See the module notes for what is deliberately not read.
    """
    low = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", remove_protected(text).lower())  # "ninety-five"
    if _CURRENCY.search(low) or _NOT_AN_EXPECTATION.search(low):
        return None
    found = [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(low)]
    tokens = [f[0] for f in found]
    amounts: list[tuple[int, int, int]] = []  # value, start, end in the text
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
            elif nxt in _NOT_MONEY:
                i = end  # "30 days", "3 offers": a count, not money
                continue
            elif nxt == "k":
                return None
            if value < 1000:
                value *= 1000
            if not MIN_PAY <= value <= MAX_PAY:
                return None  # a number that is not money: "2026", "5000"
        else:
            spoken = _spoken(tokens, i)
            if spoken is None:
                i += 1
                continue
            value, end = spoken
            if end < len(tokens) and tokens[end] in _NOT_MONEY:
                i = end
                continue
            if value < 1000:
                value *= 1000
            if not MIN_PAY <= value <= MAX_PAY:
                i = end
                continue
        if _period_follows(tokens, end):
            return None  # hourly, daily or monthly: not a yearly figure
        if any(w in _NEGATORS for w in tokens[max(i - 2, 0) : i]):
            return None  # a figure they turned down
        amounts.append((int(value), found[i][1], found[end - 1][2]))
        i = end
    if len(amounts) == 1:
        return amounts[0][0], amounts[0][0]
    if len(amounts) != 2:
        return None
    (a, _, a_end), (b, b_start, _) = amounts
    gap = low[a_end:b_start].strip(" ,")
    between = re.search(r"\bbetween\s+(?:about |around |roughly )?\$?$", low[: amounts[0][1]])
    if gap in _JOINERS or (gap == "and" and between):
        return min(a, b), max(a, b)
    return None


def stated_pay(facts: dict[str, str], turns: list[tuple[int, str, str]]) -> str | None:
    """What they said they hope to earn, as text that parses: the interview's fact, else their
    answer to the question about pay they hope for. Never any other line that mentions pay."""
    fact = facts.get("pay_expectation")
    if fact and parse_pay(fact):
        return fact
    answer = None
    for i, (_, speaker, text) in enumerate(turns[:-1]):
        if (
            speaker == "interviewer"
            and re.search(r"\b(?:pay|salary|compensation)\b", text, re.I)
            and re.search(r"\b(?:hop\w*|expect\w*|looking for|target|ideal|aim\w*|want|range)\b",
                          text, re.I)
            and not re.search(
                r"\b(?:current\w*|earn\w*|make|making|last|previous|past)\b", text, re.I
            )
            and turns[i + 1][1] == "candidate"
        ):  # fmt: skip
            answer = turns[i + 1][2]  # the latest such answer wins
    return answer if answer and parse_pay(answer) else None


def pay_fit(stated: str | None, role_min: int | None, role_max: int | None) -> PayFit:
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
