"""Import-side models for records published by the Dummy University API."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, HttpUrl, StringConstraints

RecordId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]
Nonblank = Annotated[str, StringConstraints(pattern=r"\S")]
RecordKind = Literal["program", "lab", "position"]


class UniversityRecord(BaseModel):
    id: RecordId
    university_id: RecordId
    name: Nonblank
    description: str
    updated_at: AwareDatetime
    source_url: HttpUrl


class Program(UniversityRecord):
    department: Nonblank
    degree_level: Literal["BSc", "MSc", "PhD"]


class Lab(UniversityRecord):
    research_areas: list[str]


class Position(UniversityRecord):
    lab_id: RecordId
    program_id: RecordId | None = None
    position_type: Literal["Research Assistant", "Internship", "PhD"]
    status: Literal["open", "closed"]
    application_deadline: date
