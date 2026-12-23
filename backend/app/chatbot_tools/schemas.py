"""Input and output models of the chatbot tools (NFR-22; D-10.3-07).

The tools take no user data (D-10.3-02), and every input rejects unknown arguments.
"""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.chatbot_tools.ports import Kind, Relation

Id = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Institution = Annotated[str, StringConstraints(max_length=200)]
Limit = Annotated[int, Field(ge=1, le=10)]


# --- Inputs ----------------------------------------------------------------------------------


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchOpportunitiesIn(_Input):
    query: str = Field("", max_length=300)
    institution: Institution | None = None
    deadline_from: date | None = None  # deadline on or after this day; no deadline always passes
    limit: Limit = 5


class GetOpportunityIn(_Input):
    id: Id


class CompareOpportunitiesIn(_Input):
    ids: list[Id] = Field(min_length=2, max_length=5)

    @field_validator("ids")
    @classmethod
    def different(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("the ids must be different")
        return ids


class SearchUniversityRecordsIn(_Input):
    query: str = Field(min_length=1, max_length=300)
    kind: Kind | None = None
    institution: Institution | None = None
    limit: Limit = 5


class GetUniversityRecordIn(_Input):
    id: Id


# --- Outputs ---------------------------------------------------------------------------------


class Source(BaseModel):
    """A record that the answer used. The chat turns type and id into a link (NFR-24)."""

    type: Literal["opportunity", "program", "lab", "position"]
    id: str
    title: str
    source_url: str | None


class OpportunitySummary(BaseModel):
    id: str
    title: str
    institution: str | None
    deadline: date | None
    summary: str


class RequirementOut(BaseModel):
    rule_type: str
    threshold: dict[str, Any]
    must_have: bool


class OpportunityDetail(BaseModel):
    id: str
    title: str
    institution: str | None
    deadline: date | None
    description: str
    requirements: list[RequirementOut]


class RecordSummary(BaseModel):
    id: str
    kind: Kind
    name: str
    institution: str | None
    summary: str
    source_url: str | None


class LinkOut(BaseModel):
    relation: Relation
    id: str
    kind: Kind
    name: str


class RecordDetail(BaseModel):
    id: str
    kind: Kind
    name: str
    institution: str | None
    description: str
    source_url: str | None
    details: dict[str, Any]  # the allowed fields of the kind only (NFR-07, C10-3)
    links: list[LinkOut]


class _Answer(BaseModel):
    """found is false when no record matches: the chat then says "not in our data" (FR-54)."""

    found: bool
    sources: list[Source]


class OpportunitiesAnswer(_Answer):
    results: list[OpportunitySummary]
    total_matches: int = Field(ge=0)


class OpportunityAnswer(_Answer):
    results: list[OpportunityDetail]


class ComparisonAnswer(_Answer):
    results: list[OpportunityDetail]
    not_found: list[str]


class RecordsAnswer(_Answer):
    results: list[RecordSummary]


class RecordAnswer(_Answer):
    results: list[RecordDetail]
