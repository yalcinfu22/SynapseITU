"""Manual verification of accounts with documented exhausted delivery (FR-04).

The exhausted shared outbox row doubles as a pending request. Its payload and
credential are absent; clearing the subject reference closes the request.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ManualVerificationRequest(BaseModel):
    request_id: str
    user_id: UUID
    name: str
    email: str
    failed_at: datetime


class ManualVerificationPage(BaseModel):
    items: list[ManualVerificationRequest]


class ManualVerificationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approved: bool
    confirmed: bool
    identity_checked: bool = False
