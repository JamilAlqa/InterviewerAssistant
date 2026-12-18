"""Persona sheets and the invented role files they are interviewed against.

A sheet has two parts. What the candidate player may see: resume, facts, speaking style and what
they would say about pay, location, start date and work authorization. And what only the judge
sees: the expected top role, the expected flags, and which must-haves the person truly meets and
truly lacks, each as a few keywords.
"""

from pathlib import Path

import yaml
from pydantic import BaseModel

PERSONAS_DIR = Path(__file__).resolve().parent.parent.parent / "tests" / "personas"


class Answers(BaseModel):
    pay: str
    location: str
    start_date: str
    work_authorization: str
    email: str | None = None  # when asked; the resume may not carry it


class Truth(BaseModel):
    """A true statement about the person, found in role requirements by its keywords."""

    keys: list[str]
    roles: list[str] = []  # role slugs it applies to; empty means every role
    note: str = ""


class ExpectedFlags(BaseModel):
    work_authorized: bool | None = None
    pay_fit: str | None = None  # against the expected top role
    location_fit: bool | None = None


class Persona(BaseModel):
    slug: str
    name: str
    email: str | None = None
    resume: str
    speaking_style: str
    facts: list[str]
    answers: Answers
    expected_top_role: str | None = None
    expected_flags: ExpectedFlags = ExpectedFlags()
    meets: list[Truth] = []
    lacks: list[Truth] = []
    heard_as: list[str] = []  # the speech-to-text slips this person speaks with

    def player_sheet(self) -> str:
        """Everything the candidate player may know. Nothing about roles or how it is judged."""
        facts = "\n".join(f"- {f}" for f in self.facts)
        a = self.answers
        return (
            f"Your name: {self.name}\n\n"
            f"Your resume, as you sent it:\n{self.resume.strip()}\n\n"
            f"What is true about you, beyond the resume:\n{facts}\n\n"
            f"How you speak: {self.speaking_style}\n\n"
            "What you would say when asked:\n"
            f"- About the pay you hope for: {a.pay}\n"
            f"- About where you are and where you would work: {a.location}\n"
            f"- About when you could start: {a.start_date}\n"
            f"- About work authorization and sponsorship: {a.work_authorization}\n"
            + (f"- About your email address: {a.email or self.email}\n" if a.email or self.email
               else "")
        )  # fmt: skip


class RoleFile(BaseModel):
    slug: str
    client_name: str
    text: str


def persona_slugs(root: Path = PERSONAS_DIR) -> list[str]:
    return sorted(p.stem for p in root.glob("*.yaml") if p.stem != "roles")


def load_persona(slug: str, root: Path = PERSONAS_DIR) -> Persona:
    path = root / f"{slug}.yaml"
    if slug == "roles" or not path.exists():
        raise LookupError(f"no persona {slug!r}; known: {', '.join(persona_slugs(root))}")
    return Persona(slug=slug, **yaml.safe_load(path.read_text()))


def load_roles(root: Path = PERSONAS_DIR) -> list[RoleFile]:
    entries = yaml.safe_load((root / "roles.yaml").read_text())
    return [
        RoleFile(slug=e["slug"], client_name=e["client_name"], text=(root / e["file"]).read_text())
        for e in entries
    ]
