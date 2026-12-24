"""Validate outbox payloads and derive recipient-specific delivery inputs."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError, model_validator

from app.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationKind,
    ObjectReference,
)


class _RecipientEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    recipient_id: UUID


class ApplicationStatusEvent(_RecipientEvent):
    application_id: UUID
    transition_id: UUID


class ApplicationSubmittedEvent(_RecipientEvent):
    """A new application: the owner receives it and the student gets a confirmation."""

    application_id: UUID
    side: Literal["owner", "student"]


class AnswerEvent(_RecipientEvent):
    reply_id: UUID
    # Older payloads have no parent kind: they were all replies to questions.
    parent_kind: Literal["question", "discussion"] = "question"


class InterestEvent(_RecipientEvent):
    request_id: UUID
    phase: Literal["sent", "accepted", "declined", "withdrawn"]


class DeadlineEvent(_RecipientEvent):
    opportunity_id: UUID
    deadline_at: AwareDatetime


class ModerationEvent(_RecipientEvent):
    report_id: UUID
    outcome: Literal["post_hidden", "user_warned"]


class ImportFailureEvent(_RecipientEvent):
    run_id: UUID


class DataExportEvent(_RecipientEvent):
    """The user's own data export finished: its zip is ready, or it failed (#253)."""

    job_id: UUID
    outcome: Literal["ready", "failed"]


class BoostEvent(_RecipientEvent):
    question_id: UUID
    event_key: str

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if self.event_key != f"question-settled:{self.question_id}":
            raise ValueError("Settlement identity does not match the question.")
        return self


type NotificationEvent = (
    ApplicationStatusEvent
    | ApplicationSubmittedEvent
    | AnswerEvent
    | InterestEvent
    | DeadlineEvent
    | ModerationEvent
    | BoostEvent
    | ImportFailureEvent
    | DataExportEvent
)

_EVENT_MODELS: dict[str, type[NotificationEvent]] = {
    "application.status_changed": ApplicationStatusEvent,
    "application.submitted": ApplicationSubmittedEvent,
    "board.answer_created": AnswerEvent,
    "interest.changed": InterestEvent,
    "deadline.approaching": DeadlineEvent,
    "moderation.outcome": ModerationEvent,
    "boost.settled": BoostEvent,
    "university_import.failed": ImportFailureEvent,
    "data_export.finished": DataExportEvent,
}
NOTIFICATION_TOPICS = tuple(_EVENT_MODELS)

_INTEREST_KINDS: dict[str, NotificationKind] = {
    "sent": "interest_sent",
    "accepted": "interest_accepted",
    "declined": "interest_declined",
    "withdrawn": "interest_withdrawn",
}


class InvalidNotificationEvent(ValueError):
    """An outbox event cannot be processed by the notification service."""


def paid_boost_from_credit_row(row: Mapping[str, object]) -> BoostEvent | None:
    """Validate the authoritative #88 settlement and project only an actual payout."""
    total, payout = row.get("amount"), row.get("boost_payout_amount")
    if type(total) is not int or type(payout) is not int or total <= 0 or not 0 <= payout <= total:
        raise InvalidNotificationEvent("Invalid credit settlement amounts.")
    try:
        event = BoostEvent.model_validate({name: row.get(name) for name in BoostEvent.model_fields})
    except ValidationError:
        pass
    else:
        return event if payout else None
    raise InvalidNotificationEvent("Invalid credit settlement identity.")


def parse_event(topic: str, payload: str | bytes) -> NotificationEvent:
    """Validate the JSON wire format without passing raw inputs to errors."""
    model = _EVENT_MODELS.get(topic)
    if model is not None:
        try:
            return model.model_validate_json(payload)
        except ValidationError:
            pass
    raise InvalidNotificationEvent("Invalid notification event.")


def delivery_for(event: NotificationEvent, now: datetime) -> NotificationDelivery:
    match event:
        case ApplicationStatusEvent():
            category, kind = "application_status", "application_status"
            key = f"application-status:{event.transition_id}"
            target = ObjectReference("application", event.application_id)
        case ApplicationSubmittedEvent():
            category = "application_status"
            kind = "application_received" if event.side == "owner" else "application_sent"
            key = f"application-submitted:{event.application_id}:{event.side}"
            target = ObjectReference("application", event.application_id)
        case AnswerEvent():
            category = "answers"
            kind = "answer" if event.parent_kind == "question" else "reply"
            key = f"answer:{event.reply_id}"
            target = ObjectReference("post", event.reply_id)
        case InterestEvent():
            category, kind = "interest_requests", _INTEREST_KINDS[event.phase]
            key = f"interest:{event.request_id}:{event.phase}"
            target = ObjectReference("interest_request", event.request_id)
        case DeadlineEvent():
            category, kind = "deadlines", "deadline"
            deadline = event.deadline_at.astimezone(UTC).isoformat()
            key = f"deadline:{event.opportunity_id}:{deadline}"
            target = ObjectReference("opportunity", event.opportunity_id)
        case ModerationEvent():
            category, kind = "moderation_outcomes", event.outcome
            key = f"moderation:{event.report_id}"
            target = ObjectReference("moderation_outcome", event.report_id)
        case ImportFailureEvent():
            category, kind = "university_import_failures", "university_import_failed"
            key = f"university-import-failed:{event.run_id}"
            target = ObjectReference("university_import_run", event.run_id)
        case DataExportEvent():
            category = "data_exports"
            kind = "data_export_ready" if event.outcome == "ready" else "data_export_failed"
            key = f"data-export:{event.job_id}:{event.outcome}"
            target = ObjectReference("data_export", event.job_id)
        case BoostEvent():
            category, kind = "question_boosts", "question_boost"
            key = event.event_key
            target = ObjectReference("post", event.question_id)
        case _:
            raise InvalidNotificationEvent("Invalid notification event.")
    return NotificationDelivery(
        recipient_id=event.recipient_id,
        event_key=key,
        category=category,
        notification=Notification(id=uuid4(), kind=kind, target=target, created_at=now),
    )
