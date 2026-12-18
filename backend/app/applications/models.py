"""Applications and their history (schema of WBS-14.7, migration 005)."""

from dataclasses import dataclass, field
from datetime import datetime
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
