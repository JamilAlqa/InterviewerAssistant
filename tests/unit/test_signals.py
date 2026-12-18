import pytest

from app.matching.signals import is_us_location, work_auth


@pytest.mark.parametrize(
    "text",
    [
        "Miami. English and Spanish. US citizen.",
        "Green Card holder, open to hybrid.",
        "Authorized to work in the US without sponsorship.",
        "U.S. Citizen with active Secret clearance",
        "Permanent resident (green card).",
    ],
)
def test_work_auth_yes(text):
    status, evidence = work_auth(text)
    assert status == "yes" and evidence


@pytest.mark.parametrize(
    "text",
    [
        "I will require H-1B sponsorship.",
        "Currently on OPT (STEM extension).",
        "Requires visa sponsorship to work in the US.",
        "Open to roles; on H1B visa.",
        "Currently on F-1 visa, graduating May.",
        "STEM OPT EAD valid through 2027.",
        "i am open to transfer my H1B",
    ],
)
def test_work_auth_no(text):
    status, evidence = work_auth(text)
    assert status == "no" and evidence


def test_work_auth_no_from_filename():
    assert work_auth("", "Aakash_SharmaTNvisaapplicant_AEMAAA.pdf")[0] == "no"


@pytest.mark.parametrize(
    "text",
    [
        "Fluent in Hindi, studied at IIT Bombay.",
        "Worked in Bengaluru and London before moving to Austin.",
        "Built OPTimization pipelines and cyber security tooling for citizens' portals.",
        "Entity recognition for ICD-10 and CPT extraction from clinical notes.",
        "Reached about 0.90 F1 on held-out data.",
        "Tuned L1 cache usage and H4 layout parsing.",
        "Optimized OPT-175B inference.",
        "",
    ],
)
def test_work_auth_unknown(text):
    assert work_auth(text)[0] == "unknown"


def test_no_beats_yes_when_both_present():
    assert work_auth("Not a US citizen; requires H-1B transfer.")[0] == "no"


@pytest.mark.parametrize(
    "loc,expected",
    [
        ("Miami-Fort Lauderdale Area", True),
        ("Chicago, Illinois, United States", True),
        ("Austin, TX", True),
        ("United States", True),
        ("Greater Seattle Area", True),
        ("Dallas-Fort Worth Metroplex", True),
        ("New York City Metropolitan Area", True),
        ("San Francisco Bay Area", True),
        ("Toronto, Ontario, Canada", False),
        ("Bengaluru, Karnataka, India", False),
        ("Málaga, Andalusia, Spain", False),
        ("Poland", False),
        ("Abu Dhabi Emirate, United Arab Emirates", False),
        ("Greater London Area", False),
        ("", None),
        ("Remote", None),
    ],
)
def test_is_us_location(loc, expected):
    assert is_us_location(loc) is expected


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("I'm not authorized to work in the US.", "no"),
        ("I am not legally authorized to work in the United States", "no"),
        ("Yes, I'm authorized, and no, I wouldn't need sponsorship.", "yes"),
        ("No, I do not need sponsorship.", "yes"),
        ("I don't require visa sponsorship", "yes"),
        ("I would not need sponsorship", "yes"),
        ("I'll need sponsorship in the future", "no"),
        ("Yes, I need sponsorship.", "no"),
    ],
)
def test_work_auth_spoken_negation(text, status):
    assert work_auth(text)[0] == status
