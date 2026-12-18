"""Whether where the candidate is fits where the role is. Pure functions, no guessing."""

import re
from dataclasses import dataclass
from typing import Literal

from app.matching.signals import _STATES, is_us_location

YesNo = Literal["yes", "no", "not_said"]
_COUNTRY_WIDE = {"united states", "usa", "us", "u.s.", "u.s.a.", "remote", "anywhere", "nationwide",
                 "united states (remote)", "remote (us)", "us remote", "remote, us"}  # fmt: skip
# Other names of the same US city.
_SAME_CITY = {
    "nyc": "new york", "new york city": "new york", "manhattan": "new york",
    "brooklyn": "new york", "queens": "new york", "the bronx": "new york", "bronx": "new york",
    "staten island": "new york", "sf": "san francisco", "dc": "washington", "d.c.": "washington",
    "washington dc": "washington", "washington d.c.": "washington", "philly": "philadelphia",
    "vegas": "las vegas",
}  # fmt: skip
_MODES = {
    "onsite": re.compile(r"on[- ]?site|in[- ](?:the[- ])?office|in[- ]person"),
    "hybrid": re.compile(r"hybrid"),
    "remote": re.compile(r"remote"),
}


@dataclass(frozen=True)
class StatedLocation:
    """Where the candidate says they are and what they accept, as read from the interview."""

    city: str = ""
    state: str = ""
    country: str = ""
    relocation: Literal["places", "anywhere", "no", "not_said"] = "not_said"
    relocate_to: tuple[str, ...] = ()
    onsite: YesNo = "not_said"
    hybrid: YesNo = "not_said"
    remote: YesNo = "not_said"
    turn_n: int | None = None  # where they spoke about relocating


def _city(name: str) -> str:
    low = re.sub(r"\s+", " ", name).strip().lower()
    return _SAME_CITY.get(low, low)


def _state(name: str) -> str:
    """The full name in lower case of a US state, from its name or two-letter code, else ""."""
    name = name.strip()
    full = _STATES.get(name.upper(), name).lower()
    return full if full in {s.lower() for s in _STATES.values()} else ""


def _in_us(s: StatedLocation) -> bool | None:
    if s.city.strip().lower() in _SAME_CITY:
        return True
    # The city keeps its place: signals reads a two-letter state only after a comma.
    rest = [p for p in (s.state, s.country) if p.strip()]
    return is_us_location(", ".join([s.city or "-", *rest]))


def _same_city(s: StatedLocation, role_location: str) -> bool:
    city, *rest = re.split(r"[,(]", role_location)
    if not s.city or _city(s.city) != _city(city):
        return False
    mine, theirs = _state(s.state), _state(rest[0]) if rest else ""
    return not (mine and theirs) or mine == theirs


def location_fit(
    stated: StatedLocation | None, role_location: str, work_model: str
) -> bool | None:
    """True, False, or None when it cannot be told.

    False: the candidate turned down every work model the role has, or is in another country (the
    US against the rest, with signals.is_us_location) and did not offer to move. True: a US
    candidate and a role open across the US (remote, or placed in the whole country), or a role
    tied to the city the candidate is in. Everything else is None: two US cities say nothing about
    the distance, a wish to relocate is for the recruiter to confirm, and two places outside the US
    are not compared.
    """
    if stated is None:
        return None
    role_us, candidate_us = is_us_location(role_location), _in_us(stated)
    if role_us is None or candidate_us is None:
        return None
    if candidate_us != role_us:
        return None if stated.relocation in ("places", "anywhere") else False
    if not candidate_us:
        return None
    modes = [m for m, pattern in _MODES.items() if pattern.search(work_model.lower())]
    if modes and all(getattr(stated, m) == "no" for m in modes):
        return False
    if modes == ["remote"] or role_location.strip().lower() in _COUNTRY_WIDE:
        return True
    return True if _same_city(stated, role_location) else None
