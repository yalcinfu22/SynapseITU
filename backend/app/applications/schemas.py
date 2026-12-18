"""Request and response models of the application endpoints (the API contract)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.applications.models import ApplicationEvent, ApplicationView, Status


class StatusChange(BaseModel):
    """The owner sets under_review, accepted or rejected; the student sets withdrawn (FR-31)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["under_review", "accepted", "rejected", "withdrawn"]


class HistoryEntry(BaseModel):
    previous_status: Status | None  # None for the submission
    new_status: Status
    actor_id: UUID | None
    occurred_at: datetime

    @classmethod
    def of(cls, event: ApplicationEvent) -> "HistoryEntry":
        return cls(
            previous_status=event.previous_status,
            new_status=event.new_status,
            actor_id=event.actor_id,
            occurred_at=event.occurred_at,
        )


class ApplicationOut(BaseModel):
    id: UUID
    opportunity_id: UUID
    student_id: UUID
    status: Status
    created_at: datetime
    updated_at: datetime
    history: list[HistoryEntry]  # oldest first (FR-32)

    @classmethod
    def of(cls, view: ApplicationView) -> "ApplicationOut":
        a = view.application
        return cls(
            id=a.id,
            opportunity_id=a.opportunity_id,
            student_id=a.student_id,
            status=a.status,
            created_at=a.created_at,
            updated_at=a.updated_at,
            history=[HistoryEntry.of(e) for e in view.history],
        )


class ApplicationList(BaseModel):
    items: list[ApplicationOut]
