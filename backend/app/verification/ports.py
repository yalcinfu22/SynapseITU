"""What the e-mail verification needs from other modules (WBS-1.2).

Only interfaces. The adapters come with the shared auth persistence of WBS-1.1 (Najib, #76):
the outbox of the registration (#103), the ``users`` table and the shared ``auth_tokens``
table with ``purpose = 'verify'``. The in-memory fakes of the tests follow these contracts.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class DeliveryJob:
    """One verification delivery intent of the outbox."""

    id: str
    user_id: UUID
    attempts: int  # failed sends so far


class Outbox(Protocol):
    async def due(self, now: datetime, limit: int) -> list[DeliveryJob]:
        """Open jobs whose retry time has come (or that have none), oldest first. Jobs that
        wait for an Admin are not due."""
        ...

    async def begin_dispatch(self, job_id: str) -> bool:
        """Fence an external send against expired or superseded claims."""
        ...

    async def done(self, job_id: str) -> None: ...

    async def uncertain(self, job_id: str) -> None:
        """Record an unknown SMTP result without automatically replaying the send."""
        ...

    async def failed(self, job_id: str, attempts: int, retry_at: datetime | None) -> None:
        """Record a failed send. ``retry_at`` None: no more retries, the account waits for
        an Admin's manual approval (FR-04, N-08); WBS-2.2 lists these jobs."""
        ...

    async def add(self, user_id: UUID) -> None:
        """A new job for a new link (resend)."""
        ...


class Accounts(Protocol):
    async def pending_email(self, user_id: UUID) -> str | None:
        """The current address of an unverified, active account; None when the account is
        verified, suspended or deleted, so no mail is sent."""
        ...


class TokenCheck(StrEnum):
    VERIFIED = "verified"
    ALREADY_VERIFIED = "already_verified"
    INVALID = "invalid"
    EXPIRED = "expired"
    DOMAIN_NOT_ALLOWED = "domain_not_allowed"


class VerificationTokens(Protocol):
    async def save(
        self, user_id: UUID, digest: str, issued_at: datetime, expires_at: datetime
    ) -> bool:
        """Store a new link only for a still-pending active user; return whether stored.
        Earlier links stay valid until expiry or successful verification."""
        ...

    async def last_issued(self, user_id: UUID) -> datetime | None: ...

    async def verify(
        self, digest: str, now: datetime, domain_allowed: Callable[[str], bool]
    ) -> TokenCheck:
        """One transaction: lock the account first, then read and lock the token,

        - unknown digest or suspended account: INVALID
        - the user is verified already: ALREADY_VERIFIED
        - used token: INVALID; ``now`` at or after its expiry: EXPIRED
        - ``domain_allowed(current e-mail)`` is false: DOMAIN_NOT_ALLOWED (nothing changes)
        - otherwise set ``users.verified_at = now`` (and the institution of the domain), mark
          every verification token of the user as used, and return VERIFIED.
        """
        ...


class InstitutionDomains(Protocol):
    async def allowed(self) -> frozenset[str]:
        """The domains of ``institution_domains``, lower case."""
        ...
