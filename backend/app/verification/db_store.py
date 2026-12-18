"""The four ports of the e-mail verification over PostgreSQL (WBS-1.2; ADR-0003).

- ``SqlOutbox``: the delivery jobs in ``verification_jobs``.
- ``SqlAccounts``: the address of an unverified, active account in ``users``.
- ``SqlVerificationTokens``: the link digests in ``auth_tokens`` (purpose ``verify``), the
  table of the authentication module.
- ``SqlInstitutionDomains``: ``institution_domains`` of the baseline.

``enqueue_verification`` is the writer that the registration calls inside its own
transaction, so an account never exists without its first delivery job.
"""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.registration import VerificationDeliveryIntent
from app.db import Database
from app.verification.ports import DeliveryJob, TokenCheck

_ADD_JOB = text("INSERT INTO verification_jobs (id, user_id) VALUES (:id, :user_id)")


async def enqueue_verification(session: AsyncSession, intent: VerificationDeliveryIntent) -> None:
    """In the caller's transaction: no commit here and no mail."""
    await session.execute(_ADD_JOB, {"id": uuid4(), "user_id": intent.user_id})


class SqlOutbox:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def due(self, now: datetime, limit: int) -> list[DeliveryJob]:
        query = text(
            "SELECT id, user_id, attempts FROM verification_jobs "
            "WHERE state = 'open' AND (retry_at IS NULL OR retry_at <= :now) "
            "ORDER BY created_at, id LIMIT :limit"
        )
        async with self._database.transaction():
            rows = await self._database.session().execute(query, {"now": now, "limit": limit})
            return [DeliveryJob(str(row.id), row.user_id, row.attempts) for row in rows]

    async def done(self, job_id: str) -> None:
        await self._run(
            "UPDATE verification_jobs SET state = 'done' WHERE id = :id", {"id": UUID(job_id)}
        )

    async def failed(self, job_id: str, attempts: int, retry_at: datetime | None) -> None:
        # No retry time: no more retries, the job waits for an Admin (FR-04).
        await self._run(
            "UPDATE verification_jobs SET attempts = :attempts, retry_at = :retry_at, "
            "state = :state WHERE id = :id",
            {
                "id": UUID(job_id),
                "attempts": attempts,
                "retry_at": retry_at,
                "state": "manual" if retry_at is None else "open",
            },
        )

    async def add(self, user_id: UUID) -> None:
        async with self._database.transaction():
            await self._database.session().execute(_ADD_JOB, {"id": uuid4(), "user_id": user_id})

    async def _run(self, sql: str, values: dict) -> None:
        async with self._database.transaction():
            await self._database.session().execute(text(sql), values)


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
    ) -> None:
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
            await self._database.session().execute(query, values)

    async def last_issued(self, user_id: UUID) -> datetime | None:
        query = text(
            "SELECT max(issued_at) FROM auth_tokens WHERE user_id = :id AND purpose = 'verify'"
        )
        async with self._database.transaction():
            return await self._database.session().scalar(query, {"id": user_id})

    async def verify(
        self, digest: str, now: datetime, domain_allowed: Callable[[str], bool]
    ) -> TokenCheck:
        """One transaction, as the port says: the token row is locked first."""
        find = text(
            "SELECT t.user_id, t.expires_at, t.consumed_at, t.revoked_at, u.email, u.verified_at "
            "FROM auth_tokens t JOIN users u ON u.id = t.user_id "
            "WHERE t.digest = :digest AND t.purpose = 'verify' FOR UPDATE OF t, u"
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
            row = (await session.execute(find, {"digest": digest})).first()
            if row is None:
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
            return TokenCheck.VERIFIED
