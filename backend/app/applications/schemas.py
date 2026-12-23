"""Request and response models of the application endpoints (the API contract)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.applications.models import (
    ApplicationEvent,
    ApplicationView,
    Contact,
    InterestRequest,
    InterestStatus,
    MemberView,
    Side,
    Status,
)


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
    # Only in the owner's applicant list; the account's name, never its e-mail.
    student_name: str | None = None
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
            student_name=view.student_name,
            status=a.status,
            created_at=a.created_at,
            updated_at=a.updated_at,
            history=[HistoryEntry.of(e) for e in view.history],
        )


class ApplicationList(BaseModel):
    items: list[ApplicationOut]


class MemberOut(BaseModel):
    name: str
    since: date


class MemberList(BaseModel):
    """``members`` is null for anyone but the owner and the members themselves."""

    count: int
    members: list[MemberOut] | None

    @classmethod
    def of(cls, view: MemberView) -> "MemberList":
        members = view.members
        return cls(
            count=view.count,
            members=None
            if members is None
            else [MemberOut(name=m.name, since=m.since) for m in members],
        )


# --- Interest requests (FR-33) ---


class InterestCreate(BaseModel):
    """A student writes to the opportunity's owner; an owner names the student."""

    model_config = ConfigDict(extra="forbid")

    message: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ] = None
    student_id: UUID | None = None  # required for an owner, not allowed for a student


class InterestDecision(BaseModel):
    """The receiver accepts or declines; the sender withdraws."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted", "declined", "withdrawn"]


class ContactOut(BaseModel):
    name: str
    email: str | None  # only once the request is accepted


class InterestRequestOut(BaseModel):
    id: UUID
    opportunity_id: UUID
    student_id: UUID
    owner_id: UUID
    initiator: Side
    message: str | None
    status: InterestStatus
    created_at: datetime
    updated_at: datetime
    decided_at: datetime | None
    # The other person of the request, for the reader (null if unknown).
    other_party: ContactOut | None = None

    @classmethod
    def of(cls, request: InterestRequest, other: Contact | None = None) -> "InterestRequestOut":
        return cls(
            id=request.id,
            opportunity_id=request.opportunity_id,
            student_id=request.student_id,
            owner_id=request.owner_id,
            initiator=request.initiator,
            message=request.message,
            status=request.status,
            created_at=request.created_at,
            updated_at=request.updated_at,
            decided_at=request.decided_at,
            other_party=None if other is None else ContactOut(name=other.name, email=other.email),
        )


class InterestRequestList(BaseModel):
    items: list[InterestRequestOut]
