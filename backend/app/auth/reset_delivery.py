"""Durable nonce-only password recovery delivery (WBS-1.1, FR-07)."""

import logging
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.recovery import PasswordRecovery, ResetDelivery, ResetDeliveryIntent
from app.auth.storage import SqlAuthRepository
from app.mailer import MailDeliveryError, Mailer

logger = logging.getLogger(__name__)


async def enqueue_reset(session: AsyncSession, intent: ResetDeliveryIntent) -> None:
    """Join the caller's transaction, even for an unknown account. Never send mail here."""
    await session.execute(
        text("INSERT INTO password_reset_jobs (nonce) VALUES (:nonce)"),
        {"nonce": intent.nonce},
    )


@dataclass(frozen=True, repr=False)
class Claim:
    nonce: str = field(repr=False)
    owner: UUID


class ResetDeliveryWorker:
    """A bounded worker with fenced leases, no SMTP calls inside a database transaction."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        delivery_key: bytes,
        mailer: Mailer,
        origin: str,
    ) -> None:
        self.sessions = sessions
        self.delivery_key = delivery_key
        self.mailer = mailer
        self.origin = origin

    async def claim(self) -> Claim | None:
        owner = uuid4()
        async with self.sessions.begin() as session:
            await session.execute(
                text("""
                    DELETE FROM password_reset_jobs
                    WHERE expires_at <= clock_timestamp()
                       OR (attempts >= 4 AND available_at <= clock_timestamp())
                """)
            )
            row = (
                await session.execute(
                    text("""
                        WITH candidate AS (
                            SELECT nonce FROM password_reset_jobs
                            WHERE available_at <= clock_timestamp()
                              AND expires_at > clock_timestamp() AND attempts < 4
                            ORDER BY available_at, nonce
                            LIMIT 1 FOR UPDATE SKIP LOCKED
                        )
                        UPDATE password_reset_jobs AS j
                        SET attempts = j.attempts + 1, claim_id = :owner,
                            available_at = clock_timestamp() + interval '7 minutes'
                        FROM candidate WHERE j.nonce = candidate.nonce
                        RETURNING j.nonce
                    """),
                    {"owner": owner},
                )
            ).one_or_none()
            return Claim(row.nonce, owner) if row is not None else None

    async def finish(self, claim: Claim, *, retry: bool = False) -> None:
        async with self.sessions.begin() as session:
            if retry:
                # Retry only while the original link can still be used. A stale claim cannot
                # acknowledge or reschedule a later worker's attempt.
                await session.execute(
                    text("""
                        UPDATE password_reset_jobs
                        SET claim_id = NULL, available_at = clock_timestamp() + interval '30 seconds'
                        WHERE nonce = :nonce AND claim_id = :owner
                    """),
                    {"nonce": claim.nonce, "owner": claim.owner},
                )
            else:
                await session.execute(
                    text(
                        "DELETE FROM password_reset_jobs WHERE nonce = :nonce AND claim_id = :owner"
                    ),
                    {"nonce": claim.nonce, "owner": claim.owner},
                )

    async def deliver_one(self) -> bool:
        claim = await self.claim()
        if claim is None:
            return False

        async with self.sessions() as session:
            recovery = PasswordRecovery(SqlAuthRepository(session), self.delivery_key)
            delivery = await recovery.prepare_delivery(ResetDeliveryIntent(claim.nonce))

        if delivery is not None:
            try:
                await send_reset_mail(self.mailer, self.origin, delivery)
            except MailDeliveryError:
                # SMTP acknowledgement can be uncertain. A retry reconstructs the same link
                # rather than issuing a new credential or extending its lifetime.
                logger.warning("password reset email delivery failed")
                await self.finish(claim, retry=True)
                return True

        await self.finish(claim)
        return True


async def send_reset_mail(mailer: Mailer, origin: str, delivery: ResetDelivery) -> None:
    # The existing reset page extracts and removes the fragment before React runs.
    # The credential never travels in the initial HTTP request URL or its referrer.
    link = f"{origin}/reset-password#token={delivery.token}"
    await mailer.send(
        delivery.email,
        "SynapseITU password reset",
        f"Use this link to reset your password (valid for 30 minutes):\n{link}\n"
        "If you did not request this, ignore this email.\n\n"
        "Parolanızı sıfırlamak için bağlantıyı kullanın (30 dakika geçerlidir).\n"
        "Bu isteği siz yapmadıysanız e-postayı yok sayın.",
    )
