"""Whether where the candidate is fits where the role is. Pure functions, no guessing."""

import re

from app.matching.signals import is_us_location

_COUNTRY_WIDE = {"united states", "usa", "us", "u.s.", "u.s.a.", "remote", "anywhere", "nationwide",
                 "united states (remote)", "remote (us)", "us remote", "remote, us"}  # fmt: skip


_REMOTE_ONLY = re.compile(
    r"remote[- ]only|only remote|fully remote|100% remote|strictly remote|must be remote|"
    r"remote work only|only (?:want|looking for|do|work) (?:\w+ ){0,2}remote"
)
_RELOCATING = re.compile(r"relocat|move to|moving to|willing to move|commut|open to moving")
_NEGATING = re.compile(
    r"\b(?:not|never|outside|far from|other than|except|no longer|used to be|moved from|"
    r"from)\b|n't\b"
)


def location_fit(stated: str | None, role_location: str, work_model: str) -> bool | None:
    """True, False, or None when it cannot be told.

    Uses signals.is_us_location on both sides. A US candidate and a US role open across the
    country (remote, or the whole of the US) fit; a US candidate and a non-US role, or the other
    way round, do not. A role tied to a city (onsite or hybrid) fits only when the candidate names
    that city; otherwise it is None, since two US places say nothing about the distance. Two
    places outside the US are None too: the country is not compared.
    """
    candidate_us = is_us_location(stated or "")
    role_us = is_us_location(role_location)
    if candidate_us is None or role_us is None:
        return None
    if candidate_us != role_us:
        return False
    if not candidate_us:
        return None
    mode = work_model.lower()
    nationwide = role_location.strip().lower() in _COUNTRY_WIDE or (
        "remote" in mode and "hybrid" not in mode and "onsite" not in mode
    )
    if nationwide:
        return True
    said = (stated or "").lower().replace("\u2019", "'")
    if _REMOTE_ONLY.search(said):
        return False  # a city-bound role, and they will only work remotely
    city = re.split(r"[,(]", role_location)[0].strip().lower()
    if not city or _RELOCATING.search(said):
        return None
    for m in re.finditer(rf"(?<!\w){re.escape(city)}(?!\w)", said):
        clause = re.split(r"[,;.!?]|\bbut\b", said[: m.start()])[-1]
        if not _NEGATING.search(clause) and not _NEGATING.search(
            re.split(r"[,;.!?]", said[: m.start()])[-1]
        ):
            return True
    return None
