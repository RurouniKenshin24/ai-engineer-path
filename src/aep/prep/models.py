"""What career prep reads out of a resume and a job post, as the model returns it."""

from typing import Literal

from pydantic import BaseModel


class Evidence(BaseModel):
    """One thing the resume says, with the words that say it."""

    id: str  # "E1", "E2", …
    kind: Literal["role", "achievement", "skill", "education", "certification"]
    text: str
    source_quote: str  # verbatim from the resume


class Profile(BaseModel):
    evidence: list[Evidence]


class Requirement(BaseModel):
    """One thing a job post asks for: a qualification it states as required ("must") or
    preferred ("nice"), or something it says the role involves ("duty")."""

    id: str  # "R1", "R2", …
    text: str
    kind: Literal["must", "nice", "duty"]


class JobInfo(BaseModel):
    company: str
    role: str
    location: str | None = None
    work_model: str | None = None
    requirements: list[Requirement]
