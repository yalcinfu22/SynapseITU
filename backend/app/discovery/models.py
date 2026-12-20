"""Discovery request and response contracts (WBS-8.3, FR-40–42)."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    model_validator,
)

DiscoveryOutcome = Literal[
    "ok",
    "empty",
    "no_interests",
    "no_cv_summary",
    "switch_off",
]

DiscoveryMode = Literal[
    "similarity",
    "full_text",
]

PublicationStatus = Literal[
    "open",
    "closed",
    "archived",
]

PublicText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
    ),
]

DEFAULT_LIMIT = 10
MAX_LIMIT = 20


class DiscoveryAvailability(BaseModel):
    """Authenticated availability check without reading personal search sources."""

    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class DiscoveryIn(BaseModel):
    """Search parameters; student identity comes from authentication."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    limit: int = Field(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
    )


class DiscoveryItem(BaseModel):
    """Public opportunity information, without an eligibility verdict."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    opportunity_id: UUID
    title: PublicText
    institution: PublicText
    status: PublicationStatus
    deadline: datetime | None = None

    @computed_field
    @property
    def link(self) -> str:
        """Generate the source link locally from the opportunity ID."""
        return f"/opportunities/{self.opportunity_id}"


class DiscoveryOut(BaseModel):
    """Independent discovery result with explicit outcome and mode."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    outcome: DiscoveryOutcome
    mode: DiscoveryMode | None = None
    coverage_degraded: bool = False
    items: list[DiscoveryItem] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        """Enforce consistency between outcome, mode and result items."""
        if self.outcome == "ok":
            if not self.items:
                raise ValueError("Successful discovery requires at least one item.")

            if self.mode is None:
                raise ValueError("Successful discovery requires a matching mode.")

        elif self.outcome == "empty":
            if self.items:
                raise ValueError("An empty discovery result cannot contain items.")

            if self.mode is None:
                raise ValueError("A completed empty search requires a matching mode.")

        else:
            if self.coverage_degraded:
                raise ValueError("An inactive search cannot report degraded coverage.")

            if self.items:
                raise ValueError("An inactive search cannot contain items.")

            if self.mode is not None:
                raise ValueError("An inactive search cannot have a matching mode.")

        opportunity_ids = [item.opportunity_id for item in self.items]

        if len(opportunity_ids) != len(set(opportunity_ids)):
            raise ValueError("Discovery results cannot contain duplicate opportunities.")

        return self
