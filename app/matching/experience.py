"""Years of experience from the parsed resume, for the scorer to read as data. Pure functions."""

import re
from dataclasses import dataclass
from datetime import date

from app.candidates.schemas import CandidateProfile
from app.matching.years import total_years, years_matching


@dataclass(frozen=True)
class Experience:
    total: float
    matching: float | None  # years in jobs that match the role's keywords; None without keywords
    left_out: int  # jobs without a usable start or end date


_YM = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")


def _ym(value: str) -> int | None:
    m = _YM.fullmatch(value)
    return int(m[1]) * 12 + int(m[2]) if m else None


def jobs_as_dicts(profile: CandidateProfile) -> tuple[list[dict], int]:
    """Jobs in the shape app.matching.years wants, and how many were left out.

    A current job (end None) becomes "present". A job with an unknown date is left out rather
    than guessed.
    """
    jobs, left_out = [], 0
    for j in profile.jobs:
        end = "present" if j.end is None else j.end
        start_m, end_m = _ym(j.start), (None if end == "present" else _ym(end))
        if start_m is not None and (end == "present" or (end_m is not None and start_m <= end_m)):
            jobs.append({"title": j.title, "text": j.summary, "start": j.start, "end": end})
        else:
            left_out += 1
    return jobs, left_out


def experience(profile: CandidateProfile, keywords: list[str], today: date) -> Experience:
    jobs, left_out = jobs_as_dicts(profile)
    return Experience(
        total=total_years(jobs, today),
        matching=years_matching(jobs, keywords, today) if keywords else None,
        left_out=left_out,
    )
