"""Request and response models of the opportunity endpoints (the API contract)."""

from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.opportunities.models import (
    Institution,
    InstitutionKind,
    LocationType,
    Opportunity,
    ProjectStatus,
    Status,
    WorkTime,
)
from app.opportunities.requirements import RuleType, validate_threshold

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
]
Weight = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
MAX_REQUIREMENTS = 30
MAX_TAGS = 10
City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
ContactText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Phone = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=30, pattern=r"^\+?[0-9 ()\-]{5,29}$")
]
Url = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=300, pattern=r"^https?://\S+$")
]


class ContactIn(BaseModel):
    """What the owner chooses to publish as the opportunity's contact (all optional)."""

    model_config = ConfigDict(extra="forbid")

    name: ContactText | None = None
    email: Email | None = None
    phone: Phone | None = None
    url: Url | None = None

    def stored(self) -> dict[str, str] | None:
        values = self.model_dump(exclude_none=True)
        return values or None


def _tags(values: list[str]) -> list[str]:
    """Each topic once (case is ignored), in the order given."""
    seen: set[str] = set()
    result = []
    for tag in values:
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            result.append(tag)
    return result


class DetailsIn(BaseModel):
    """The optional details of an opportunity. null clears one when editing."""

    work_time: WorkTime | None = None
    location_type: LocationType | None = None
    city: City | None = None
    project_status: ProjectStatus | None = None
    tags: list[Tag] = Field(default_factory=list, max_length=MAX_TAGS)
    contact: ContactIn | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_not_null(cls, v):
        return [] if v is None else v

    @field_validator("tags")
    @classmethod
    def _unique_tags(cls, v: list[str]) -> list[str]:
        return _tags(v)

    @model_validator(mode="after")
    def _remote_has_no_city(self) -> Self:
        if self.location_type == "remote" and self.city is not None:
            raise PydanticCustomError("remote_city", "A remote opportunity has no city.")
        return self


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


class OpportunityCreate(DetailsIn):
    """FR-25. ``publish`` true publishes the opportunity as open; false saves a draft."""

    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description
    institution_id: UUID
    deadline: AwareDatetime
    requirements: list[RequirementIn] = Field(default_factory=list, max_length=MAX_REQUIREMENTS)
    publish: bool = False


class OpportunityUpdate(DetailsIn):
    """FR-26. Only the fields that are sent change. ``requirements`` replaces the whole list.
    A detail sent as null is cleared."""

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
    work_time: WorkTime | None = None
    location_type: LocationType | None = None
    city: str | None = None
    project_status: ProjectStatus | None = None
    tags: list[str] = Field(default_factory=list)
    contact: dict[str, str] | None = None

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
            work_time=o.work_time,
            location_type=o.location_type,
            city=o.city,
            project_status=o.project_status,
            tags=list(o.tags),
            contact=dict(o.contact) if o.contact else None,
        )


class OpportunityList(BaseModel):
    items: list[OpportunityOut]


City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
About = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Website = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=300, pattern=r"^https?://[^\s/$.?#][^\s]*$"
    ),
]


class InstitutionOut(BaseModel):
    id: UUID
    name: str
    kind: InstitutionKind | None = None
    city: str | None = None
    website: str | None = None
    about: str | None = None

    @classmethod
    def of(cls, i: Institution) -> "InstitutionOut":
        return cls(id=i.id, name=i.name, kind=i.kind, city=i.city, website=i.website, about=i.about)


class InstitutionUpdate(BaseModel):
    """The fields that are sent change; ``null`` clears one. The name is not editable here:
    it comes from the verification allow-list."""

    model_config = ConfigDict(extra="forbid")

    kind: InstitutionKind | None = None
    city: City | None = None
    website: Website | None = None
    about: About | None = None

    @field_validator("city", "website", "about", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any) -> Any:
        return None if isinstance(value, str) and not value.strip() else value


class InstitutionList(BaseModel):
    items: list[InstitutionOut]
