"""PostgreSQL adapters. The calling operation owns the transaction and request session."""

from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.current_user import CurrentUser
from app.auth.lifecycle import Credential, RefreshState
from app.auth.recovery import ResetDeliveryIntent, WriteResetIntent
from app.auth.registration import (
    DuplicateRegistrationEmail,
    NewRegistration,
    RegistrationWriteError,
    VerificationDeliveryIntent,
)
from app.auth.tokens import AccessTokenClaims
from app.errors import ApiError

# The WBS-1.2/outbox writer inserts a durable intent using this session. It must neither
# commit the transaction nor send email. No adapter is installed by default.
WriteVerificationIntent = Callable[[AsyncSession, VerificationDeliveryIntent], Awaitable[None]]


class SqlRegistrationRepository:
    def __init__(self, db: AsyncSession, enqueue: WriteVerificationIntent):
        self.db = db
        self.enqueue = enqueue

    async def create_pending_registration(
        self, account: NewRegistration, delivery: VerificationDeliveryIntent
    ) -> None:
        if delivery.user_id != account.id:
            raise RegistrationWriteError()
        try:
            async with self.db.begin():
                inserted = await self.db.scalar(
                    text("""
                    INSERT INTO users (id, email, name, password_hash, role)
                    VALUES (:id, :email, :name, :password_hash, :role)
                    ON CONFLICT (email) DO NOTHING RETURNING id
                """),
                    {
                        "id": account.id,
                        "email": account.email,
                        "name": account.name,
                        "password_hash": account.password_hash,
                        "role": account.role,
                    },
                )
                if inserted is None:
                    raise DuplicateRegistrationEmail()
                await self.enqueue(self.db, delivery)
            return
        except (SQLAlchemyError, OSError):
            pass
        raise RegistrationWriteError()


class SqlAuthRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    @asynccontextmanager
    async def transaction(self):
        try:
            async with self.db.begin():
                yield
            return
        except (SQLAlchemyError, OSError):
            pass
        raise ApiError(503, "auth_unavailable", "Authentication is temporarily unavailable.")

    async def credentials(self, email: str) -> Credential | None:
        row = (
            await self.db.execute(
                text("SELECT id, password_hash FROM users WHERE email=:email"), {"email": email}
            )
        ).one_or_none()
        return Credential(*row) if row else None

    async def lock_account(self, user_id: UUID, email: str) -> tuple[CurrentUser, str] | None:
        row = (
            await self.db.execute(
                text("""
            SELECT id, role, verified_at IS NOT NULL, suspended_at IS NOT NULL, password_hash
            FROM users WHERE id=:id AND email=:email FOR NO KEY UPDATE
        """),
                {"id": user_id, "email": email},
            )
        ).one_or_none()
        return (CurrentUser(*row[:4]), row[4]) if row else None

    async def open_session(
        self, user_id: UUID, session_id: UUID, jti: UUID, expiry: datetime, digest: str
    ) -> None:
        await self.db.execute(
            text("""
            INSERT INTO auth_sessions (id,user_id,access_jti,expires_at)
            VALUES (:sid,:uid,:jti,:expiry)
        """),
            {"sid": session_id, "uid": user_id, "jti": jti, "expiry": expiry},
        )
        await self._insert_refresh(session_id, user_id, digest, expiry)

    async def _insert_refresh(self, sid: UUID, uid: UUID, digest: str, expiry: datetime) -> None:
        await self.db.execute(
            text("""
            INSERT INTO auth_tokens (digest,user_id,purpose,refresh_family_id,expires_at)
            VALUES (:digest,:uid,'refresh',:sid,:expiry)
        """),
            {"sid": sid, "uid": uid, "digest": digest, "expiry": expiry},
        )

    async def lock_refresh(self, digest: str) -> RefreshState | None:
        # Lock order is user, then session/token. A fresh READ COMMITTED statement sees
        # consumption by a competing refresh even when our first SELECT preceded its commit.
        uid = await self.db.scalar(
            text("""
            SELECT u.id FROM auth_tokens t JOIN users u ON u.id=t.user_id
            WHERE t.purpose='refresh' AND t.digest=:digest FOR NO KEY UPDATE OF u
        """),
            {"digest": digest},
        )
        if uid is None:
            return None
        row = (
            await self.db.execute(
                text("""
            SELECT s.id AS session_id, s.expires_at AS session_expiry, t.expires_at AS token_expiry,
                   (t.consumed_at IS NOT NULL OR t.revoked_at IS NOT NULL) AS spent,
                   s.revoked_at IS NOT NULL AS revoked, u.id AS user_id, u.role,
                   u.verified_at IS NOT NULL AS verified, u.suspended_at IS NOT NULL AS suspended
            FROM auth_tokens t JOIN auth_sessions s ON s.id=t.refresh_family_id AND s.user_id=t.user_id
            JOIN users u ON u.id=t.user_id
            WHERE t.purpose='refresh' AND t.digest=:digest FOR UPDATE OF s,t
        """),
                {"digest": digest},
            )
        ).one_or_none()
        if row is None:
            return None
        user = CurrentUser(row.user_id, row.role, row.verified, row.suspended)
        return RefreshState(
            row.session_id, user, row.session_expiry, row.token_expiry, row.spent, row.revoked
        )

    async def rotate(
        self, state: RefreshState, old: str, new: str, jti: UUID, now: datetime
    ) -> None:
        await self.db.execute(
            text("UPDATE auth_tokens SET consumed_at=:now WHERE digest=:digest"),
            {"digest": old, "now": now},
        )
        await self.db.execute(
            text("UPDATE auth_sessions SET access_jti=:jti WHERE id=:sid"),
            {"sid": state.session_id, "jti": jti},
        )
        await self._insert_refresh(state.session_id, state.user.id, new, state.session_expiry)

    async def revoke(self, session_id: UUID, now: datetime) -> None:
        await self.db.execute(
            text("""
            UPDATE auth_sessions SET revoked_at=:now WHERE id=:sid AND revoked_at IS NULL
        """),
            {"sid": session_id, "now": now},
        )

    async def revoke_all(self, user_id: UUID, now: datetime) -> None:
        await self.db.execute(
            text("""
            UPDATE auth_sessions SET revoked_at=:now WHERE user_id=:uid AND revoked_at IS NULL
        """),
            {"uid": user_id, "now": now},
        )

    async def lock_user(self, user_id: UUID) -> None:
        if not self.db.in_transaction():
            raise RuntimeError("Account credential changes require a caller-owned transaction.")
        await self.db.execute(
            text("SELECT id FROM users WHERE id=:uid FOR NO KEY UPDATE"), {"uid": user_id}
        )

    async def revoke_account_credentials(self, user_id: UUID, now: datetime) -> None:
        """Used by password changes and suspension. The caller commits the account change,
        audit and revocation together. Acquiring an already held user lock is safe.
        """
        await self.lock_user(user_id)
        await self.revoke_all(user_id, now)
        await self.db.execute(
            text("""
            UPDATE auth_tokens SET revoked_at=:now WHERE user_id=:uid AND purpose IN ('reset', 'verify')
            AND consumed_at IS NULL AND revoked_at IS NULL
        """),
            {"uid": user_id, "now": now},
        )

    async def schedule_reset(
        self,
        email: str,
        digest: str,
        expiry: datetime,
        intent: ResetDeliveryIntent,
        enqueue: WriteResetIntent,
    ) -> None:
        await self.db.execute(
            text("""
            INSERT INTO auth_tokens (digest, user_id, purpose, expires_at)
            SELECT CAST(:digest AS text), id, 'reset', CAST(:expiry AS timestamptz)
            FROM users WHERE email=:email FOR NO KEY UPDATE
        """),
            {"digest": digest, "expiry": expiry, "email": email},
        )
        # Queue the same nonce-only job even for a miss. An outbox failure is an
        # availability error for every caller and rolls back any credential insert.
        await enqueue(self.db, intent)

    async def active_reset_owner(self, digest: str, now: datetime) -> UUID | None:
        return await self.db.scalar(
            text("""
            SELECT user_id FROM auth_tokens WHERE digest=:digest AND purpose='reset'
            AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>:now
        """),
            {"digest": digest, "now": now},
        )

    async def reset_recipient(self, digest: str, now: datetime) -> str | None:
        return await self.db.scalar(
            text("""
            SELECT u.email FROM users u JOIN auth_tokens t ON t.user_id=u.id
            WHERE t.digest=:digest AND t.purpose='reset' AND t.consumed_at IS NULL
            AND t.revoked_at IS NULL AND t.expires_at>:now
        """),
            {"digest": digest, "now": now},
        )

    async def consume_reset(self, digest: str, user_id: UUID, now: datetime) -> bool:
        return (
            await self.db.scalar(
                text("""
            UPDATE auth_tokens SET consumed_at=:now WHERE digest=:digest AND user_id=:uid
            AND purpose='reset' AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>:now
            RETURNING true
        """),
                {"digest": digest, "uid": user_id, "now": now},
            )
            is True
        )

    async def replace_password(self, user_id: UUID, encoded: str) -> None:
        await self.db.execute(
            text("UPDATE users SET password_hash=:encoded WHERE id=:uid"),
            {"uid": user_id, "encoded": encoded},
        )

    async def identity(
        self, claims: AccessTokenClaims, now: datetime
    ) -> tuple[CurrentUser, datetime] | None:
        row = (
            await self.db.execute(
                text("""
            SELECT u.id, u.role, u.verified_at IS NOT NULL, u.suspended_at IS NOT NULL, s.expires_at
            FROM auth_sessions s JOIN users u ON u.id=s.user_id
            WHERE s.user_id=:uid AND s.access_jti=:jti AND s.revoked_at IS NULL AND s.expires_at>:now
        """),
                {"uid": claims.user_id, "jti": claims.token_id, "now": now},
            )
        ).one_or_none()
        return (CurrentUser(*row[:4]), row[4]) if row else None
