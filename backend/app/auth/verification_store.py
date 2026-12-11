"""Transaction-scoped SQL ports for WBS-1.2. No email processing or HTTP endpoints."""

import hashlib
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.tokens import digest_opaque_token

VerificationOutcome = Literal["verified", "invalid", "domain_not_allowed"]


def _proof_digest(user_id: UUID, email: str, token: str) -> str:
    # The mailbox is part of the proof even if the account address changes after issue.
    raw_digest = digest_opaque_token(token)
    return hashlib.sha256(f"verify\0{user_id}\0{email}\0{raw_digest}".encode()).hexdigest()


class VerificationStore:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def pending_recipient(self, user_id: UUID) -> str | None:
        if not self.db.in_transaction():
            raise RuntimeError("Verification requires a caller-owned transaction.")
        return await self.db.scalar(
            text("""
            SELECT email FROM users WHERE id=:uid AND verified_at IS NULL
            AND suspended_at IS NULL FOR UPDATE
        """),
            {"uid": user_id},
        )

    async def record_issued_token(self, user_id: UUID, email: str, token: str) -> bool:
        """Record Ahmed's freshly generated opaque credential for the current pending mailbox."""
        pending = await self.pending_recipient(user_id)
        if pending is None or pending != email:
            return False
        digest = _proof_digest(user_id, pending, token)
        await self.db.execute(
            text("""
            INSERT INTO auth_tokens (user_id, digest, purpose, expires_at)
            VALUES (:uid, :digest, 'verify', clock_timestamp() + interval '24 hours')
        """),
            {"uid": user_id, "digest": digest},
        )
        return True

    async def consume_and_verify(self, user_id: UUID, token: str) -> VerificationOutcome:
        """Apply valid mailbox proof and the current authoritative allow-list in one transaction."""
        email = await self.pending_recipient(user_id)
        if email is None:
            return "invalid"
        try:
            digest = _proof_digest(user_id, email, token)
        except ValueError:
            return "invalid"
        params = {"uid": user_id, "digest": digest}
        live = await self.db.scalar(
            text("""
            SELECT true FROM auth_tokens WHERE user_id=:uid AND digest=:digest AND purpose='verify'
            AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>clock_timestamp() FOR UPDATE
        """),
            params,
        )
        if not live:
            return "invalid"
        institution = await self.db.scalar(
            text("""
            SELECT institution_id FROM institution_domains WHERE domain=:domain FOR SHARE
        """),
            {"domain": email.rsplit("@", 1)[-1]},
        )
        if institution is None:
            return "domain_not_allowed"
        applied = await self.db.scalar(
            text("""
            WITH proof AS (
                UPDATE auth_tokens SET consumed_at=clock_timestamp()
                WHERE user_id=:uid AND digest=:digest AND purpose='verify'
                  AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>clock_timestamp()
                RETURNING user_id
            )
            UPDATE users SET verified_at=clock_timestamp(), institution_id=:institution
            FROM proof WHERE users.id=proof.user_id RETURNING true
        """),
            params | {"institution": institution},
        )
        return "verified" if applied else "invalid"
