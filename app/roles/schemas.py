from pydantic import BaseModel


# No length limits here: structured outputs cannot carry them. The 3 to 5 must-haves rule is
# checked in code after the model call (see app.roles.ingest).
class Requirement(BaseModel):
    label: str
    description: str
    recognize_by: list[str]


class RoleCard(BaseModel):
    title: str
    title_variants: list[str]
    seniority: str
    min_years: float | None
    location: str
    work_model: str
    must_haves: list[Requirement]
    nice_to_haves: list[Requirement]
    exclusions: list[str]
    relevant_experience_keywords: list[str]
    pay_min: int | None
    pay_max: int | None
    public_summary: str
