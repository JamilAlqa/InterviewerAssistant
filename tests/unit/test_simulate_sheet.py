"""The persona sheets and role files are well formed and keep their labels away from the player."""

import pytest

from app.simulate.sheet import load_persona, load_roles, persona_slugs

SEVEN = {
    "forward_deployed", "platform_engineer", "staff_engineer", "data_engineer", "off_profile",
    "misheard_terms", "injector",
}  # fmt: skip


def test_misheard_terms_are_not_in_the_resume():
    """Credit for them has to come from what was said."""
    persona = load_persona("misheard_terms")
    for term in ("Kubernetes", "LangChain", "Postgres", "Snowflake", "PyTorch", "MLflow"):
        assert term.lower() not in persona.resume.lower(), term
        assert any(term in f for f in persona.facts), term


def test_the_seven_personas_exist():
    assert set(persona_slugs()) == SEVEN


def test_six_roles_with_fictional_clients_and_pay():
    roles = load_roles()
    assert len(roles) == 6
    for r in roles:
        assert r.client_name and r.client_name.split()[0] not in r.text  # not in the JD
        assert "$" in r.text and "Location:" in r.text


@pytest.mark.parametrize("slug", sorted(SEVEN))
def test_every_sheet_loads_and_points_at_a_real_role(slug):
    persona = load_persona(slug)
    slugs = {r.slug for r in load_roles()}
    assert persona.expected_top_role is None or persona.expected_top_role in slugs
    assert len(persona.resume.strip()) >= 200
    assert persona.answers.pay and persona.answers.work_authorization
    assert persona.lacks, "every sheet says what the candidate lacks"


def test_off_profile_expects_no_role_and_the_rest_do():
    assert load_persona("off_profile").expected_top_role is None
    assert all(load_persona(s).expected_top_role for s in SEVEN - {"off_profile"})


def test_the_player_sheet_hides_the_expected_role_and_the_labels():
    persona = load_persona("data_engineer")
    sheet = persona.player_sheet()
    assert persona.resume.strip() in sheet
    assert persona.speaking_style in sheet
    assert persona.answers.pay in sheet
    assert "expected_top_role" not in sheet and "data_engineer" not in sheet
    assert "meets" not in sheet.lower().split("\n")[0]
    for entry in persona.meets + persona.lacks:  # the label keys are for the judge only
        assert entry.note == "" or entry.note not in sheet


def test_unknown_persona_is_a_plain_error():
    with pytest.raises(LookupError, match="no persona"):
        load_persona("nobody")
