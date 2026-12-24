"""The opportunity record and its requirements (schema of WBS-14.7)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, get_args
from uuid import UUID

from app.auth.current_user import CurrentUser

Status = Literal["draft", "open", "closed", "archived"]
WorkTime = Literal["full_time", "part_time", "flexible"]
LocationType = Literal["on_site", "remote", "hybrid"]
ProjectStatus = Literal["planned", "ongoing", "completed"]
WORK_TIMES: tuple[WorkTime, ...] = ("full_time", "part_time", "flexible")
LOCATION_TYPES: tuple[LocationType, ...] = ("on_site", "remote", "hybrid")


@dataclass
class Requirement:
    id: UUID
    rule_type: str
    threshold: dict[str, Any]
    must_have: bool
    weight: float


@dataclass
class Opportunity:
    id: UUID
    owner_id: UUID | None  # None: retained or system-managed record (WBS-14.7)
    institution_id: UUID
    title: str
    description: str
    deadline: datetime
    status: Status
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None = None  # first publication; None means it was never public
    requirements: list[Requirement] = field(default_factory=list)
    # Details (all optional): how and where the work happens, its stage, topics and contact.
    work_time: WorkTime | None = None
    location_type: LocationType | None = None
    city: str | None = None
    project_status: ProjectStatus | None = None
    tags: list[str] = field(default_factory=list)
    contact: dict[str, str] | None = None  # name, email, phone, url: what the owner publishes

    def accepts_applications(self, now: datetime) -> bool:
        """FR-26: a closed or archived opportunity accepts no new applications (for WBS-6.1)."""
        return self.status == "open" and now < self.deadline

    def visible_to(self, user: CurrentUser | None) -> bool:
        """Anyone sees a published opportunity, also when it is closed or archived (discovery).

        An opportunity that was never published is visible only to its owner.
        """
        if self.published_at is not None:
            return True
        return user is not None and user.id == self.owner_id


InstitutionKind = Literal[
    "university",
    "hospital",
    "private_company",
    "state_institution",
    "research_center",
    "ngo",
    "other",
]
INSTITUTION_KINDS: tuple[InstitutionKind, ...] = get_args(InstitutionKind)


@dataclass(frozen=True)
class Institution:
    """An institution an opportunity can belong to: its name, and what students read about it
    on each of its opportunities (its type, city, website and a short description)."""

    id: UUID
    name: str
    kind: InstitutionKind | None = None
    city: str | None = None
    website: str | None = None
    about: str | None = None
