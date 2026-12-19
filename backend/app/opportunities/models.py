"""The opportunity record and its requirements (schema of WBS-14.7)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.auth.current_user import CurrentUser

Status = Literal["draft", "open", "closed", "archived"]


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


@dataclass(frozen=True)
class Institution:
    """An institution an opportunity can belong to (its id and display name)."""

    id: UUID
    name: str
