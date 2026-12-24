"""In-app inbox records and delivery inputs."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

type Category = Literal[
    "application_status",
    "answers",
    "interest_requests",
    "deadlines",
    "moderation_outcomes",
    "question_boosts",
    "university_import_failures",
    "data_exports",
]
CATEGORIES: tuple[Category, ...] = (
    "application_status",
    "answers",
    "interest_requests",
    "deadlines",
    "moderation_outcomes",
    "question_boosts",
    "university_import_failures",
    "data_exports",
)

type NotificationKind = Literal[
    "application_status",
    "application_received",
    "application_sent",
    "answer",
    "reply",
    "interest_sent",
    "interest_accepted",
    "interest_declined",
    "interest_withdrawn",
    "deadline",
    "post_hidden",
    "user_warned",
    "question_boost",
    "university_import_failed",
    "data_export_ready",
    "data_export_failed",
]
type ObjectKind = Literal[
    "application",
    "post",
    "interest_request",
    "opportunity",
    "moderation_outcome",
    "university_import_run",
    "data_export",
]


@dataclass(frozen=True)
class ObjectReference:
    kind: ObjectKind
    id: UUID


@dataclass(frozen=True)
class Notification:
    id: UUID
    kind: NotificationKind
    target: ObjectReference
    created_at: datetime
    read_at: datetime | None = None


@dataclass(frozen=True)
class NotificationCursor:
    created_at: datetime
    id: UUID


@dataclass(frozen=True)
class NotificationPreference:
    category: Category
    enabled: bool
    # An e-mail copy of each in-app notice of the category (on when no row is stored).
    email: bool = True


@dataclass(frozen=True)
class NotificationDelivery:
    recipient_id: UUID
    event_key: str
    category: Category
    notification: Notification


class DeliveryOutcome(StrEnum):
    CREATED = "created"
    DUPLICATE = "duplicate"
    DISABLED = "disabled"
    RECIPIENT_UNAVAILABLE = "recipient_unavailable"
