"""The four ports of the e-mail verification over PostgreSQL (WBS-1.2; ADR-0003).

- ``SqlOutbox``: the shared outbox with fenced delivery claims.
- ``SqlAccounts``: the address of an unverified, active account in ``users``.
- ``SqlVerificationTokens``: the link digests in ``auth_tokens`` (purpose ``verify``), the
  table of the authentication module.
- ``SqlInstitutionDomains``: ``institution_domains`` of the baseline.

``enqueue_verification`` is the writer that the registration calls inside its own
transaction, so an account never exists without its first delivery job.
"""

import json
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.registration import VerificationDeliveryIntent
from app.db import Database
from app.outbox import VERIFICATION_TOPIC, Claim, PostgresOutbox, close_exhausted_verifications
from app.outbox import enqueue_verification as enqueue_intent
from app.verification.ports import DeliveryJob, TokenCheck


async def enqueue_verification(session: AsyncSession, intent: VerificationDeliveryIntent) -> None:
    """Use the caller's transaction and the shared delivery schema."""
    await enqueue_intent(session, intent.user_id)


class SqlOutbox:
    """Adapter of the verification port to the shared leased queue."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._queue = PostgresOutbox(sessions)

    @staticmethod
    def _claim(job_id: str) -> Claim:
        key, token = job_id.split(":", 1)
        return Claim(key, UUID(token), VERIFICATION_TOPIC, "")

    async def due(self, now: datetime, limit: int) -> list[DeliveryJob]:
        # Leases use the database clock, not clocks on individual workers.
        jobs = []
        for _ in range(limit):
            claim = await self._queue.claim_verification()
            if claim is None:
                break
            if claim.subject_id is None:
                await self._queue.finish_verification(claim, "recipient_unavailable")
                continue
            if json.loads(claim.payload) != {"user_id": str(claim.subject_id)}:
                await self._queue.finish_verification(claim, "invalid_payload")
                continue
            jobs.append(
                DeliveryJob(f"{claim.event_key}:{claim.claim_id}", claim.subject_id, claim.attempts)
            )
        return jobs

    async def begin_dispatch(self, job_id: str) -> bool:
        return await self._queue.begin_verification_dispatch(self._claim(job_id))

    async def done(self, job_id: str) -> None:
        await self._queue.finish_verification(self._claim(job_id), "handled")

    async def uncertain(self, job_id: str) -> None:
        await self._queue.finish_verification(self._claim(job_id), "delivery_uncertain")

    async def failed(self, job_id: str, attempts: int, retry_at: datetime | None) -> None:
        await self._queue.retry_verification(self._claim(job_id), retry_at)

    async def add(self, user_id: UUID) -> None:
        async with self._sessions.begin() as session:
            await enqueue_intent(session, user_id)


class SqlAccounts:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def pending_email(self, user_id: UUID) -> str | None:
        query = text(
            "SELECT email FROM users "
            "WHERE id = :id AND verified_at IS NULL AND suspended_at IS NULL"
        )
        async with self._database.transaction():
            return await self._database.session().scalar(query, {"id": user_id})


class SqlInstitutionDomains:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def allowed(self) -> frozenset[str]:
        async with self._database.transaction():
            rows = await self._database.session().execute(
                text("SELECT domain FROM institution_domains")
            )
            return frozenset(row.domain for row in rows)


class SqlVerificationTokens:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(
        self, user_id: UUID, digest: str, issued_at: datetime, expires_at: datetime
    ) -> bool:
        query = text(
            "INSERT INTO auth_tokens (digest, user_id, purpose, issued_at, expires_at) "
            "VALUES (:digest, :user_id, 'verify', :issued_at, :expires_at)"
        )
        values = {
            "digest": digest,
            "user_id": user_id,
            "issued_at": issued_at,
            "expires_at": expires_at,
        }
        async with self._database.transaction():
            session = self._database.session()
            pending = await session.scalar(
                text(
                    "SELECT id FROM users WHERE id=:id AND verified_at IS NULL "
                    "AND suspended_at IS NULL FOR NO KEY UPDATE"
                ),
                {"id": user_id},
            )
            if pending is None:
                return False
            await session.execute(query, values)
            return True

    async def last_issued(self, user_id: UUID) -> datetime | None:
        query = text(
            "SELECT max(issued_at) FROM auth_tokens WHERE user_id = :id AND purpose = 'verify'"
        )
        async with self._database.transaction():
            return await self._database.session().scalar(query, {"id": user_id})

    async def verify(
        self, digest: str, now: datetime, domain_allowed: Callable[[str], bool]
    ) -> TokenCheck:
        """Lock the account first, then read/lock the token in a fresh statement."""
        lock_user = text(
            "SELECT u.id FROM auth_tokens t JOIN users u ON u.id=t.user_id "
            "WHERE t.digest=:digest AND t.purpose='verify' FOR NO KEY UPDATE OF u"
        )
        find = text(
            "SELECT t.user_id, t.expires_at, t.consumed_at, t.revoked_at, u.email, u.verified_at, u.suspended_at "
            "FROM auth_tokens t JOIN users u ON u.id = t.user_id "
            "WHERE t.digest = :digest AND t.purpose = 'verify' FOR UPDATE OF t"
        )
        # The institution of the longest domain that the address is in.
        mark_user = text(
            "UPDATE users SET verified_at = :now, institution_id = ("
            "  SELECT institution_id FROM institution_domains "
            "  WHERE :domain = domain OR :domain LIKE '%.' || domain "
            "  ORDER BY length(domain) DESC LIMIT 1) "
            "WHERE id = :user_id"
        )
        use_tokens = text(
            "UPDATE auth_tokens SET consumed_at = :now "
            "WHERE user_id = :user_id AND purpose = 'verify' AND consumed_at IS NULL"
        )
        async with self._database.transaction():
            session = self._database.session()
            if await session.scalar(lock_user, {"digest": digest}) is None:
                return TokenCheck.INVALID
            row = (await session.execute(find, {"digest": digest})).first()
            if row is None or row.suspended_at is not None:
                return TokenCheck.INVALID
            if row.verified_at is not None:
                return TokenCheck.ALREADY_VERIFIED
            if row.consumed_at is not None or row.revoked_at is not None:
                return TokenCheck.INVALID
            if now >= row.expires_at:
                return TokenCheck.EXPIRED
            if not domain_allowed(row.email):
                return TokenCheck.DOMAIN_NOT_ALLOWED
            values = {"now": now, "user_id": row.user_id}
            domain = row.email.rpartition("@")[2].lower()
            await session.execute(mark_user, {**values, "domain": domain})
            await session.execute(use_tokens, values)
            await close_exhausted_verifications(session, row.user_id)
            return TokenCheck.VERIFIED
