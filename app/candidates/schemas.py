from pydantic import BaseModel


class Job(BaseModel):
    title: str
    company: str
    start: str  # "YYYY-MM"; "" when the resume gives no usable start date
    end: str | None  # "YYYY-MM"; None only for a current job; "" when the end is unknown
    summary: str


class CandidateProfile(BaseModel):
    name: str
    email: str | None
    location: str | None
    headline: str | None
    jobs: list[Job]
    skills: list[str]
    education: list[str]
