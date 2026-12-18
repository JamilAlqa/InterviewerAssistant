"""Explicit work-authorization and US-location signals.

Work authorization is only ever read from explicit statements. Nothing is inferred
from names, schools, languages or past countries.
"""

from __future__ import annotations

import re

_YES = [
    r"\bu\.?\s?s\.?\s?citizen(ship)?\b",
    r"\bamerican citizen\b",
    r"\bgreen\s?card\b",
    r"\bpermanent resident\b",
    r"\bauthori[sz]ed to work in the (us|u\.s\.|usa|united states)\b(?![^.]*\brequir)",
]
# These say "no" in their own words, so a negation before them is not a reversal.
_YES_SELF_NEGATIVE = [
    r"\b(no|without) (visa )?sponsorship\b",
    r"\bdoes not require (visa )?sponsorship\b",
    # spoken: "I wouldn't need sponsorship", "I don't require visa sponsorship"
    r"\b(?:do(?:es)?n['\u2019]t|do(?:es)? not|would(?:n['\u2019]t| not)|will(?:n['\u2019]t| not)|"
    r"never) (?:need|require) (?:a )?(?:visa )?sponsorship\b",
]
_NO = [
    r"\bh-?1b\b",
    r"\bh-?4 (ead|visa|dependent)\b",
    r"\bl-?1 visa\b",
    r"\bf-?1 (visa|student)\b",
    r"\b(on|stem) opt\b",
    r"\bopt (ead|extension|visa)\b",
    r"\b(on cpt|cpt (ead|visa|work authori[sz]ation))\b",
    r"\btn visa\b",
    r"\bvisa applicant\b",
    r"\b(requires?|need|needs|requiring) (a )?(visa )?sponsorship\b",
    r"\bsponsorship (is )?required\b",
]
_NO_SELF_NEGATIVE = [
    r"\b(?:not|n['\u2019]t|never)\s+(?:\w+\s+)?authori[sz]ed to work\b",
    r"\bunauthori[sz]ed to work\b",
]
# A pattern that follows a negation ("wouldn't need sponsorship", "not authorized") says the
# opposite. Spoken answers are full of these; resumes hardly are.
_NEGATION_BEFORE = re.compile(
    r"(?:\bno|\bnot|n['\u2019]t|\bnever|\bwithout)\s+(?:\w+\s+){0,2}$", re.I
)
_NEGATED_YES = re.compile(r"\bnot (a |an )?(u\.?\s?s\.?|american)\s?citizen\b", re.I)
_FILENAME_NO = ["tnvisa", "h1b", "visaapplicant", "visasponsorship", "needsponsorship"]


def _snippet(text: str, m: re.Match) -> str:
    a, b = max(m.start() - 40, 0), min(m.end() + 40, len(text))
    return re.sub(r"\s+", " ", text[a:b]).strip()


def _negated(text: str, m: re.Match) -> bool:
    """True if the match is the object of a negation ("not authorized", "wouldn't need ...").

    Only for the patterns that are not themselves negative: "no sponsorship" is a yes.
    """
    if m.re.pattern in _YES_SELF_NEGATIVE or m.re.pattern in _NO_SELF_NEGATIVE:
        return False
    return bool(_NEGATION_BEFORE.search(text[max(m.start() - 30, 0) : m.start()]))


def work_auth(text: str, filename: str = "") -> tuple[str, str]:
    """Return ("yes" | "no" | "unknown", evidence)."""
    compact = re.sub(r"[^a-z0-9]", "", filename.lower())
    for k in _FILENAME_NO:
        if k in compact:
            return "no", f"filename: {filename}"
    for pat in _NO + _NO_SELF_NEGATIVE:
        for m in re.finditer(pat, text, re.I):
            if not _negated(text, m):
                return "no", _snippet(text, m)
    if not _NEGATED_YES.search(text):
        for pat in _YES + _YES_SELF_NEGATIVE:
            for m in re.finditer(pat, text, re.I):
                if not _negated(text, m):
                    return "yes", _snippet(text, m)
    return "unknown", ""


_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
    "DC": "District of Columbia",
}
_STATE_NAMES = {v.lower() for v in _STATES.values()}
_US_METROS = [
    "new york",
    "los angeles",
    "chicago",
    "houston",
    "phoenix",
    "philadelphia",
    "san antonio",
    "san diego",
    "dallas",
    "fort worth",
    "austin",
    "jacksonville",
    "san jose",
    "columbus",
    "charlotte",
    "indianapolis",
    "san francisco",
    "bay area",
    "silicon valley",
    "seattle",
    "denver",
    "washington dc",
    "washington d.c.",
    "boston",
    "nashville",
    "detroit",
    "portland",
    "las vegas",
    "atlanta",
    "miami",
    "fort lauderdale",
    "minneapolis",
    "raleigh",
    "durham",
    "salt lake city",
    "tampa",
    "orlando",
    "pittsburgh",
    "st. louis",
    "cincinnati",
    "kansas city",
    "cleveland",
    "sacramento",
    "baltimore",
    "milwaukee",
    "richmond",
    "boise",
    "hartford",
    "buffalo",
    "albany",
    "new orleans",
    "oklahoma city",
    "louisville",
    "memphis",
    "omaha",
    "des moines",
    "tucson",
    "albuquerque",
    "honolulu",
    "anchorage",
    "metroplex",
    "research triangle",
    "twin cities",
    "greater sacramento",
    "inland empire",
]
_NON_US = [
    "canada",
    "india",
    "united kingdom",
    "england",
    "scotland",
    "ireland",
    "germany",
    "france",
    "spain",
    "italy",
    "netherlands",
    "poland",
    "portugal",
    "romania",
    "ukraine",
    "russia",
    "china",
    "japan",
    "singapore",
    "australia",
    "new zealand",
    "brazil",
    "mexico",
    "argentina",
    "colombia",
    "chile",
    "peru",
    "nigeria",
    "kenya",
    "egypt",
    "south africa",
    "pakistan",
    "bangladesh",
    "sri lanka",
    "nepal",
    "philippines",
    "vietnam",
    "indonesia",
    "malaysia",
    "thailand",
    "israel",
    "turkey",
    "türkiye",
    "united arab emirates",
    "uae",
    "saudi arabia",
    "qatar",
    "mongolia",
    "sweden",
    "norway",
    "denmark",
    "finland",
    "switzerland",
    "austria",
    "belgium",
    "czechia",
    "czech republic",
    "hungary",
    "greece",
    "london",
    "toronto",
    "vancouver",
    "bengaluru",
    "bangalore",
    "hyderabad",
    "dubai",
    "abu dhabi",
]


def is_us_location(loc: str) -> bool | None:
    """True if clearly US, False if clearly elsewhere, None if empty/ambiguous."""
    s = (loc or "").strip()
    if not s or s.lower() in {"remote", "anywhere", "worldwide"}:
        return None
    low = s.lower()
    if re.search(r"\b(united states|usa|u\.s\.a\.?|u\.s\.)\b", low) or re.search(r"(^|, )US$", s):
        return True
    parts = [p.strip() for p in s.split(",")]
    if parts[-1].lower() in _NON_US:
        return False
    for p in parts[1:]:
        if p.upper() in _STATES and len(p) == 2:
            return True
    for p in parts:
        if p.lower() in _STATE_NAMES:
            return True
    if any(re.search(rf"\b{re.escape(c)}\b", low) for c in _NON_US):
        return False
    if any(re.search(rf"\b{re.escape(c)}\b", low) for c in _US_METROS):
        return True
    return None
