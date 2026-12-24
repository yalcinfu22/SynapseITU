"""Validated student profile sections (FR-17, FR-18).

The five sections follow the JSONB data contract established
by WBS-14.7. Eligibility vocabulary is shared with WBS-7.1.
"""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.eligibility.models import DEGREE_LEVELS

NonBlankText = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
    ),
]


def normalize_terms(values: list[str]) -> list[str]:
    """Normalize whitespace and remove case-insensitive duplicates."""
    result: list[str] = []
    seen: set[str] = set()

    for value in values:
        normalized = " ".join(value.split())
        key = normalized.casefold()

        if key not in seen:
            seen.add(key)
            result.append(normalized)

    return result


class ProfileModel(BaseModel):
    """Reject unexpected fields in all profile models."""

    model_config = ConfigDict(extra="forbid")


class EducationEntry(ProfileModel):
    institution: NonBlankText
    degree_level: NonBlankText
    field: NonBlankText
    start_date: date
    end_date: date | None = None

    grade: float | None = Field(
        default=None,
        strict=True,
        ge=0,
        allow_inf_nan=False,
    )

    grade_scale: float | None = Field(
        default=None,
        strict=True,
        gt=0,
        allow_inf_nan=False,
    )

    @field_validator("degree_level")
    @classmethod
    def validate_degree_level(cls, value: str) -> str:
        if value not in DEGREE_LEVELS:
            raise ValueError("Unsupported degree level.")
        return value

    @model_validator(mode="after")
    def validate_education(self) -> Self:
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("End date must not precede start date.")

        if (self.grade is None) != (self.grade_scale is None):
            raise ValueError("Grade and grade scale must be provided together.")

        if (
            self.grade is not None
            and self.grade_scale is not None
            and self.grade > self.grade_scale
        ):
            raise ValueError("Grade must not exceed the grading scale.")

        return self


class ProjectEntry(ProfileModel):
    title: NonBlankText
    description: NonBlankText


class ProfilePreferences(ProfileModel):
    locations: list[NonBlankText] = Field(default_factory=list)
    opportunity_types: list[NonBlankText] = Field(default_factory=list)
    # The working time the student looks for; the search marks the opportunities that fit it.
    work_time: Literal["full_time", "part_time", "flexible"] | None = None

    @field_validator("locations", "opportunity_types")
    @classmethod
    def validate_terms(cls, values: list[str]) -> list[str]:
        return normalize_terms(values)


class ProfileData(ProfileModel):
    """The five editable sections of a student profile."""

    education: list[EducationEntry] = Field(default_factory=list)
    skills: list[NonBlankText] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    interests: list[NonBlankText] = Field(default_factory=list)
    preferences: ProfilePreferences = Field(default_factory=ProfilePreferences)

    @field_validator("skills", "interests")
    @classmethod
    def validate_terms(cls, values: list[str]) -> list[str]:
        return normalize_terms(values)
