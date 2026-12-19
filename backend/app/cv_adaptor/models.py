"""Structured CV adaptation outputs (FR-22, NFR-22)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

AssessmentStatus = Literal[
    "met",
    "partly_met",
    "missing",
]

SuggestionKind = Literal[
    "reorder_section",
    "highlight",
    "add_keyword",
    "reword",
]

Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
    ),
]


class RequirementAssessment(BaseModel):
    """An assessment referencing existing CV evidence."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    requirement_id: Identifier

    status: AssessmentStatus

    evidence_ids: list[Identifier] = Field(
        max_length=50,
    )


class SuggestionDraft(BaseModel):
    """An evidence-backed proposal, not unrestricted generated text."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    kind: SuggestionKind

    evidence_ids: list[Identifier] = Field(
        min_length=1,
        max_length=50,
    )


class AdaptationDraft(BaseModel):
    """Schema-validated LLM output before grounding checks."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    assessments: list[RequirementAssessment] = Field(
        min_length=1,
        max_length=100,
    )

    suggestions: list[SuggestionDraft] = Field(
        max_length=100,
    )
