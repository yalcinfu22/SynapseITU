"""The jobs of the data export on PostgreSQL (#253, phase two of #140).

A job is one export of one user. It starts in ``preparing``. A worker claims it with the
lease of the outbox: the claim counts an attempt and holds the job until ``available_at``,
so a worker that stops in the middle gives the job back when the lease ends. After the third
attempt the job is ``failed`` and its user is told; the zip is never kept half. A finished
zip stays in the job's row until the cleanup removes it 24 hours later (``expired``).

The notice "your data export is ready" (or "failed") goes to the shared outbox in the same
transaction that finishes the job, so the notice exists exactly when the result does.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.current_user import CurrentUser
from app.db import AsyncSession
from app.outbox import enqueue_notification

TOPIC = "data_export.finished"
MAX_ATTEMPTS = 3
# A long export is far shorter than this. A lease that ends gives the job to the next claim.
LEASE = timedelta(minutes=10)
# Waits after the first and the second failed attempt.
RETRY_DELAYS = (timedelta(seconds=30), timedelta(minutes=2))
# One export for each user in this time, also when it failed (#253).
EXPORT_INTERVAL = timedelta(hours=24)
# The file of a finished export is removed this long after it is ready.
FILE_LIFETIME = timedelta(hours=24)

type JobState = Literal["preparing", "ready", "failed", "expired"]


@dataclass(frozen=True)
class ExportJob:
    id: UUID
    state: JobState
    created_at: datetime
    finished_at: datetime | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class JobClaim:
    job_id: UUID
    claim_id: UUID
    user: CurrentUser
    attempt: int


@dataclass(frozen=True)
class StoredFile:
    """What the download route needs. ``content`` is set only for a ready, unexpired job."""

    state: JobState
    filename: str | None = None
    content: bytes | None = field(default=None, repr=False)


class AccountGone(Exception):
    """The account of the user does not exist any more."""


_COLUMNS = "id, state, created_at, finished_at, expires_at"
_INTERVAL = {"interval": EXPORT_INTERVAL}


def _job(row) -> ExportJob:
    return ExportJob(
        row["id"], row["state"], row["created_at"], row["finished_at"], row["expires_at"]
    )


async def _notify(db: AsyncSession, user_id: UUID, job_id: UUID, outcome: str) -> None:
    payload = {"recipient_id": str(user_id), "job_id": str(job_id), "outcome": outcome}
    await enqueue_notification(db, TOPIC, json.dumps(payload, separators=(",", ":")))


class SqlExportJobs:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def latest(self, user_id: UUID) -> ExportJob | None:
        async with self._sessions() as db:
            row = (
                (
                    await db.execute(
                        text(f"""
                        SELECT {_COLUMNS} FROM data_export_jobs WHERE user_id = :uid
                        ORDER BY created_at DESC, id DESC LIMIT 1
                    """),
                        {"uid": user_id},
                    )
                )
                .mappings()
                .one_or_none()
            )
        return None if row is None else _job(row)

    async def blocking(self, user_id: UUID) -> ExportJob | None:
        """The export of the last 24 hours that stops a new one, in any state."""
        async with self._sessions() as db:
            return await self._blocking(db, user_id)

    @staticmethod
    async def _blocking(db: AsyncSession, user_id: UUID) -> ExportJob | None:
        row = (
            (
                await db.execute(
                    text(f"""
                    SELECT {_COLUMNS} FROM data_export_jobs
                    WHERE user_id = :uid
                      AND created_at > clock_timestamp() - CAST(:interval AS interval)
                    ORDER BY created_at DESC, id DESC LIMIT 1
                """),
                    {"uid": user_id, **_INTERVAL},
                )
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else _job(row)

    async def start(self, user_id: UUID) -> ExportJob | None:
        """A new job, or None when an export of the last 24 hours stops it. The user's row
        is locked first, so two starts at the same moment cannot both pass the check."""
        async with self._sessions.begin() as db:
            exists = await db.scalar(
                text("SELECT true FROM users WHERE id = :uid FOR NO KEY UPDATE"), {"uid": user_id}
            )
            if not exists:
                raise AccountGone
            if await self._blocking(db, user_id) is not None:
                return None
            row = (
                (
                    await db.execute(
                        text(f"""
                        INSERT INTO data_export_jobs (id, user_id) VALUES (:id, :uid)
                        RETURNING {_COLUMNS}
                    """),
                        {"id": uuid4(), "uid": user_id},
                    )
                )
                .mappings()
                .one()
            )
        return _job(row)

    async def claim(self) -> JobClaim | None:
        """Commit one lease before the export is built. A job whose last lease ended after
        the third attempt is failed here, and its user is told."""
        while True:
            async with self._sessions.begin() as db:
                row = (
                    (
                        await db.execute(
                            text("""
                            SELECT j.id, j.user_id, j.attempt_count, u.role,
                                u.verified_at IS NOT NULL AS verified,
                                u.suspended_at IS NOT NULL AS suspended
                            FROM data_export_jobs AS j JOIN users AS u ON u.id = j.user_id
                            WHERE j.state = 'preparing' AND j.available_at <= clock_timestamp()
                            ORDER BY j.available_at, j.id LIMIT 1
                            FOR UPDATE OF j SKIP LOCKED
                        """)
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    return None
                if row["attempt_count"] >= MAX_ATTEMPTS:
                    await self._fail(db, row["id"], row["user_id"])
                    continue
                token = uuid4()
                await db.execute(
                    text("""
                        UPDATE data_export_jobs SET attempt_count = attempt_count + 1,
                            claim_id = :token, available_at = clock_timestamp() + CAST(:lease AS interval)
                        WHERE id = :id
                    """),
                    {"token": token, "id": row["id"], "lease": LEASE},
                )
                user = CurrentUser(row["user_id"], row["role"], row["verified"], row["suspended"])
                return JobClaim(row["id"], token, user, row["attempt_count"] + 1)

    async def complete(self, claim: JobClaim, filename: str, content: bytes) -> bool:
        """Keep the zip and tell the user. False when the lease is not held any more: then
        another claim owns the job, or the account was deleted with its jobs."""
        async with self._sessions.begin() as db:
            user_id = await db.scalar(
                # One time for the lease check, finished_at and expires_at.
                text("""
                    WITH n AS (SELECT clock_timestamp() AS at)
                    UPDATE data_export_jobs SET state = 'ready', filename = :filename,
                        content = :content, claim_id = NULL, finished_at = n.at,
                        expires_at = n.at + CAST(:lifetime AS interval)
                    FROM n
                    WHERE id = :id AND claim_id = :token AND state = 'preparing'
                      AND available_at > n.at
                    RETURNING user_id
                """),
                {
                    "filename": filename,
                    "content": content,
                    "lifetime": FILE_LIFETIME,
                    "id": claim.job_id,
                    "token": claim.claim_id,
                },
            )
            if user_id is None:
                return False
            await _notify(db, user_id, claim.job_id, "ready")
        return True

    async def fail(self, claim: JobClaim, *, final: bool = False) -> None:
        """Try again after a pause, or after the third attempt (or a ``final`` failure such
        as a too large export) fail the job and tell the user."""
        async with self._sessions.begin() as db:
            owned = await db.scalar(
                text("""
                    SELECT user_id FROM data_export_jobs
                    WHERE id = :id AND claim_id = :token AND state = 'preparing'
                      AND available_at > clock_timestamp()
                    FOR UPDATE
                """),
                {"id": claim.job_id, "token": claim.claim_id},
            )
            if owned is None:
                return
            if final or claim.attempt >= MAX_ATTEMPTS:
                await self._fail(db, claim.job_id, owned)
                return
            await db.execute(
                text("""
                    UPDATE data_export_jobs SET claim_id = NULL,
                        available_at = clock_timestamp() + CAST(:delay AS interval)
                    WHERE id = :id
                """),
                {"id": claim.job_id, "delay": RETRY_DELAYS[claim.attempt - 1]},
            )

    @staticmethod
    async def _fail(db: AsyncSession, job_id: UUID, user_id: UUID) -> None:
        await db.execute(
            text("""
                UPDATE data_export_jobs SET state = 'failed', claim_id = NULL,
                    finished_at = clock_timestamp()
                WHERE id = :id
            """),
            {"id": job_id},
        )
        await _notify(db, user_id, job_id, "failed")

    async def download(self, user_id: UUID, job_id: UUID) -> StoredFile | None:
        """The file of the user's own job; None for a job of another user or none at all.
        A ready file past its time counts as expired, also before the cleanup has run. One
        time decides both the state and the content, and a ready row without content (which
        the table does not allow) also counts as expired, never as an error."""
        async with self._sessions() as db:
            row = (
                (
                    await db.execute(
                        text("""
                        WITH n AS (SELECT clock_timestamp() AS at)
                        SELECT state, filename,
                            CASE WHEN state = 'ready' AND expires_at > n.at
                                THEN content END AS content
                        FROM data_export_jobs, n WHERE id = :id AND user_id = :uid
                    """),
                        {"id": job_id, "uid": user_id},
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        if row["state"] == "ready" and row["content"] is None:
            return StoredFile("expired")
        if row["state"] != "ready":
            return StoredFile(row["state"])
        return StoredFile("ready", row["filename"], bytes(row["content"]))

    async def expire(self) -> int:
        """Remove the files that were ready 24 hours ago. The job stays, as "expired"."""
        async with self._sessions.begin() as db:
            result = await db.execute(
                text("""
                    UPDATE data_export_jobs SET state = 'expired', content = NULL
                    WHERE state = 'ready' AND expires_at <= clock_timestamp()
                """)
            )
        return result.rowcount
