"""Years of experience from job date ranges.

Dates are "YYYY-MM" strings, or "present" for a current job. Overlapping
jobs are merged so time is never counted twice.
"""

from __future__ import annotations

from datetime import date


def _months(ym: str, today: date) -> int:
    if ym == "present":
        return today.year * 12 + today.month - 1
    y, m = ym.split("-")
    return int(y) * 12 + int(m) - 1


def _union_years(jobs: list[dict], today: date) -> float:
    spans = sorted((_months(j["start"], today), _months(j["end"], today)) for j in jobs)
    total, cur_s, cur_e = 0, None, None
    for s, e in spans:
        if cur_e is None or s > cur_e + 1:
            if cur_e is not None:
                total += cur_e - cur_s + 1
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s + 1
    return round(total / 12, 1)


def total_years(jobs: list[dict], today: date) -> float:
    return _union_years(jobs, today)


def years_matching(jobs: list[dict], keywords: list[str], today: date) -> float:
    kws = [k.lower() for k in keywords]
    hits = [j for j in jobs if any(k in (j["title"] + " " + j["text"]).lower() for k in kws)]
    return _union_years(hits, today)
