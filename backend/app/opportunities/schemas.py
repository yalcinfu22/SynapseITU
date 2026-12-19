"""Request and response models of the opportunity endpoints (the API contract)."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.opportunities.models import Institution, Opportunity, Status
from app.opportunities.requirements import RuleType, validate_threshold

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
]
Weight = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
MAX_REQUIREMENTS = 30


class RequirementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_type: RuleType
    threshold: dict[str, Any]
    must_have: bool = True
    weight: Weight = 1.0

    @field_validator("threshold")
    @classmethod
    def _threshold_matches_rule_type(cls, v: dict[str, Any], info: ValidationInfo):
        rule_type = info.data.get("rule_type")
        if rule_type is None:  # the rule type itself is wrong and has its own error
            return v
        return validate_threshold(rule_type, v)


class OpportunityCreate(BaseModel):
    """FR-25. ``publish`` true publishes the opportunity as open; false saves a draft."""

    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description
    institution_id: UUID
    deadline: AwareDatetime
    requirements: list[RequirementIn] = Field(default_factory=list, max_length=MAX_REQUIREMENTS)
    publish: bool = False


class OpportunityUpdate(BaseModel):
    """FR-26. Only the fields that are sent change. ``requirements`` replaces the whole list."""

    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Description | None = None
    institution_id: UUID | None = None
    deadline: AwareDatetime | None = None
    requirements: list[RequirementIn] | None = Field(default=None, max_length=MAX_REQUIREMENTS)

    @field_validator("title", "description", "institution_id", "deadline", "requirements")
    @classmethod
    def _not_null(cls, v):
        # Called only for fields that are sent: leaving a field out keeps it, null is an error.
        if v is None:
            raise PydanticCustomError("null_not_allowed", "This field cannot be empty.")
        return v


class RequirementOut(BaseModel):
    id: UUID
    rule_type: RuleType
    threshold: dict[str, Any]
    must_have: bool
    weight: float


class OpportunityOut(BaseModel):
    id: UUID
    owner_id: UUID | None
    institution_id: UUID
    title: str
    description: str
    deadline: datetime
    status: Status
    requirements: list[RequirementOut]
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, o: Opportunity) -> "OpportunityOut":
        return cls(
            id=o.id,
            owner_id=o.owner_id,
            institution_id=o.institution_id,
            title=o.title,
            description=o.description,
            deadline=o.deadline,
            status=o.status,
            requirements=[
                RequirementOut(
                    id=r.id,
                    rule_type=r.rule_type,
                    threshold=r.threshold,
                    must_have=r.must_have,
                    weight=r.weight,
                )
                for r in o.requirements
            ],
            published_at=o.published_at,
            created_at=o.created_at,
            updated_at=o.updated_at,
        )


class OpportunityList(BaseModel):
    items: list[OpportunityOut]


class InstitutionOut(BaseModel):
    id: UUID
    name: str

    @classmethod
    def of(cls, i: Institution) -> "InstitutionOut":
        return cls(id=i.id, name=i.name)


class InstitutionList(BaseModel):
    items: list[InstitutionOut]
