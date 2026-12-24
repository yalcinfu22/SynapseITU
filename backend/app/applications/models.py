"""Applications and their history (schema of WBS-14.7, migration 005)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from uuid import UUID

Status = Literal["submitted", "under_review", "accepted", "rejected", "withdrawn"]

# Who may move an application from one status to another (FR-31). Accepted, rejected and
# withdrawn are final (Requirements Analysis, functional requirement notes).
OWNER_MOVES: dict[str, set[str]] = {
    "submitted": {"under_review", "accepted", "rejected"},
    "under_review": {"accepted", "rejected"},
}
STUDENT_MOVES: dict[str, set[str]] = {
    "submitted": {"withdrawn"},  # only before a decision
    "under_review": {"withdrawn"},
}
OWNER_STATUSES = {"under_review", "accepted", "rejected"}
STUDENT_STATUSES = {"withdrawn"}


@dataclass
class Application:
    id: UUID
    opportunity_id: UUID
    student_id: UUID
    status: Status
    created_at: datetime
    updated_at: datetime


@dataclass
class ApplicationEvent:
    """One status change; the submission has no previous status (FR-31, FR-32)."""

    id: UUID
    application_id: UUID
    actor_id: UUID | None
    previous_status: Status | None
    new_status: Status
    occurred_at: datetime


@dataclass
class ApplicationView:
    application: Application
    history: list[ApplicationEvent] = field(default_factory=list)  # oldest first
    # Shown to the opportunity's owner only (the applicant list).
    student_name: str | None = None


@dataclass(frozen=True)
class Member:
    """A current member of an opportunity: an accepted student (FR-50)."""

    user_id: UUID
    name: str
    since: date


@dataclass(frozen=True)
class MemberView:
    """Everyone sees how many; only the owner and the members see who (names only)."""

    count: int
    members: list[Member] | None


# --- Interest requests (FR-33) ---


@dataclass(frozen=True)
class Contact:
    """The other person of an interest request: the name always, the e-mail address only
    once the request is accepted (accepting is the consent to share it)."""

    name: str
    email: str | None


InterestStatus = Literal["pending", "accepted", "declined", "withdrawn"]
Side = Literal["student", "owner"]


@dataclass
class InterestRequest:
    """A student and an opportunity's owner tell each other they are interested. The
    ``initiator`` sent it; the other side receives it. Pending until the receiver accepts or
    declines it, or the sender withdraws it (FR-33)."""

    id: UUID
    opportunity_id: UUID
    student_id: UUID
    owner_id: UUID
    initiator: Side
    message: str | None
    status: InterestStatus
    created_at: datetime
    updated_at: datetime
    decided_at: datetime | None = None

    def sender(self) -> UUID:
        return self.student_id if self.initiator == "student" else self.owner_id

    def receiver(self) -> UUID:
        return self.owner_id if self.initiator == "student" else self.student_id
