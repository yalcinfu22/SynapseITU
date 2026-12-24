"""Two-stage N-05 account-deletion confirmation (FR-09, UC-20).

Reuses the nonce-only durable delivery pattern from password recovery:
- Stage 1 validates the authenticated session and current password, revokes any
  prior pending ``account_deletion`` token, stores a new hashed single-use token
  in ``auth_tokens`` (``purpose='account_deletion'``), and enqueues only a random
  nonce in ``account_deletion_jobs``.
- A separate worker reconstructs the opaque confirmation token using a dedicated
  HMAC delivery key and looks up the live verified email address from ``users``.
  SMTP runs strictly outside any database transaction.
- Stage 2 validates the session and current password, then atomically consumes
  the single-use token in the same transaction as ``prepare_account_erasure``
  and ``DELETE FROM users``.

No plaintext email address or raw confirmation token is stored in delivery jobs,
and no post-deletion email is ever sent.
"""

from __future__ import annotations

import base64
import hmac
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import SecretStr, StrictBool
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.api import AuthBody, BrowserTransport
from app.auth.current_user import CurrentUser, bearer_token, get_current_user
from app.auth.deletion import (
    DeletionStatus,
    EnqueueFileErasure,
    PrepareErasure,
    _blocked,
    _denied,
    _require_supported_user,
    _unavailable,
)
from app.auth.hash_work import run_hash_work
from app.auth.passwords import verify_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import (
    AccessTokenClaims,
    AccessTokenConfig,
    InvalidAccessToken,
    digest_opaque_token,
    generate_opaque_token,
    opaque_token_expires_at,
    validate_access_token,
)
from app.errors import ApiError, error_responses
from app.mailer import MailDeliveryError, Mailer
from app.profiles.cv_erasure import read_cv_erasure_obligations

logger = logging.getLogger(__name__)


def _invalid_confirmation() -> ApiError:
    return ApiError(
        422,
        "invalid_deletion_token",
        "Request a new account deletion confirmation link.",
    )


def _require_delivery_key(delivery_key: bytes) -> None:
    if not isinstance(delivery_key, bytes) or len(delivery_key) < 32:
        raise ValueError("A dedicated deletion delivery key of at least 32 bytes is required.")


def derive_deletion_token(delivery_key: bytes, nonce: str) -> str:
    """Derive a reproducible opaque token from a queued nonce and secret key."""
    _require_delivery_key(delivery_key)
    nonce_digest = bytes.fromhex(digest_opaque_token(nonce))
    mac = hmac.digest(
        delivery_key, b"synapseitu/account-deletion/v1\0" + nonce_digest, "sha256"
    )
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class DeletionConfirmationIntent:
    nonce: str = field(repr=False)


@dataclass(frozen=True, repr=False)
class DeletionConfirmationDelivery:
    email: str
    token: str


@dataclass(frozen=True, repr=False)
class DeletionClaim:
    nonce: str = field(repr=False)
    owner: UUID


async def enqueue_deletion_confirmation(
    session: AsyncSession, intent: DeletionConfirmationIntent
) -> None:
    """Insert a nonce-only delivery intent inside the caller's transaction."""
    await session.execute(
        text("INSERT INTO account_deletion_jobs (nonce) VALUES (:nonce)"),
        {"nonce": intent.nonce},
    )


async def send_deletion_confirmation_mail(
    mailer: Mailer, origin: str, delivery: DeletionConfirmationDelivery
) -> None:
    # Keep the opaque token in the URL fragment so it never travels in HTTP request
    # URLs or Referer headers.
    link = f"{origin}/account#delete-token={delivery.token}"
    await mailer.send(
        delivery.email,
        "Confirm SynapseITU account deletion",
        f"Confirm permanent account deletion (valid for 30 minutes):\n{link}\n"
        "You will need your current password to complete deletion. "
        "If you did not request this, ignore this email and change your password.\n\n"
        "Kalıcı hesap silme işlemini onaylayın (30 dakika geçerlidir):\n"
        "İşlemi tamamlamak için mevcut parolanız gerekecektir. "
        "Bu isteği siz yapmadıysanız bu e-postayı yok sayın ve parolanızı değiştirin.",
    )


class DeletionConfirmationDeliveryWorker:
    """Bounded nonce-only delivery worker; never sends SMTP inside a DB transaction."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        delivery_key: bytes,
        mailer: Mailer,
        origin: str,
    ) -> None:
        _require_delivery_key(delivery_key)
        self.sessions = sessions
        self.delivery_key = delivery_key
        self.mailer = mailer
        self.origin = origin

    async def claim(self) -> DeletionClaim | None:
        owner = uuid4()
        async with self.sessions.begin() as session:
            await session.execute(
                text("""
                    DELETE FROM account_deletion_jobs
                    WHERE expires_at <= clock_timestamp()
                       OR (attempts >= 4 AND available_at <= clock_timestamp())
                """)
            )
            row = (
                await session.execute(
                    text("""
                        WITH candidate AS (
                            SELECT nonce FROM account_deletion_jobs
                            WHERE available_at <= clock_timestamp()
                              AND expires_at > clock_timestamp() AND attempts < 4
                            ORDER BY available_at, nonce
                            LIMIT 1 FOR UPDATE SKIP LOCKED
                        )
                        UPDATE account_deletion_jobs AS j
                        SET attempts = j.attempts + 1, claim_id = :owner,
                            available_at = clock_timestamp() + interval '7 minutes'
                        FROM candidate WHERE j.nonce = candidate.nonce
                        RETURNING j.nonce
                    """),
                    {"owner": owner},
                )
            ).one_or_none()
            return DeletionClaim(row.nonce, owner) if row is not None else None

    async def prepare_delivery(
        self, intent: DeletionConfirmationIntent
    ) -> DeletionConfirmationDelivery | None:
        """Read the live verified email address before erasure; returns None if gone."""
        token = derive_deletion_token(self.delivery_key, intent.nonce)
        digest = digest_opaque_token(token)
        async with self.sessions() as session:
            email = await session.scalar(
                text("""
                    SELECT u.email
                    FROM users AS u
                    JOIN auth_tokens AS t ON t.user_id = u.id
                    WHERE t.digest = :digest
                      AND t.purpose = 'account_deletion'
                      AND t.consumed_at IS NULL
                      AND t.revoked_at IS NULL
                      AND t.expires_at > clock_timestamp()
                      AND u.verified_at IS NOT NULL
                      AND u.suspended_at IS NULL
                      AND u.role IN ('student', 'owner')
                """),
                {"digest": digest},
            )
        return DeletionConfirmationDelivery(email, token) if email is not None else None

    async def finish(self, claim: DeletionClaim, *, retry: bool = False) -> None:
        async with self.sessions.begin() as session:
            if retry:
                await session.execute(
                    text("""
                        UPDATE account_deletion_jobs
                        SET claim_id = NULL, available_at = clock_timestamp() + interval '30 seconds'
                        WHERE nonce = :nonce AND claim_id = :owner
                    """),
                    {"nonce": claim.nonce, "owner": claim.owner},
                )
            else:
                await session.execute(
                    text(
                        "DELETE FROM account_deletion_jobs "
                        "WHERE nonce = :nonce AND claim_id = :owner"
                    ),
                    {"nonce": claim.nonce, "owner": claim.owner},
                )

    async def deliver_one(self) -> bool:
        claim = await self.claim()
        if claim is None:
            return False

        delivery = await self.prepare_delivery(DeletionConfirmationIntent(claim.nonce))
        if delivery is not None:
            try:
                await send_deletion_confirmation_mail(self.mailer, self.origin, delivery)
            except MailDeliveryError:
                logger.warning("account deletion confirmation email delivery failed")
                await self.finish(claim, retry=True)
                return True

        await self.finish(claim)
        return True


class AccountDeletionConfirmation:
    """Two-stage FR-09 / N-05 confirmation service using existing auth & erasure primitives."""

    def __init__(
        self,
        db: AsyncSession,
        tokens: AccessTokenConfig,
        delivery_key: bytes,
        prepare: PrepareErasure,
        enqueue_file_erasure: EnqueueFileErasure,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        _require_delivery_key(delivery_key)
        self.db = db
        self.auth = SqlAuthRepository(db)
        self.tokens = tokens
        self._delivery_key = delivery_key
        self.prepare = prepare
        self.enqueue_file_erasure = enqueue_file_erasure
        self.clock = clock

    async def _validate_actor(
        self, actor: CurrentUser, access: str | None, *, confirmed: bool
    ) -> AccessTokenClaims:
        if confirmed is not True:
            raise ApiError(422, "deletion_confirmation_required", "Confirm account deletion.")
        _require_supported_user(actor)
        try:
            claims = (
                validate_access_token(access, self.tokens, now=self.clock()) if access else None
            )
        except InvalidAccessToken:
            claims = None
        if claims is None or claims.user_id != actor.id:
            raise _denied()
        return claims

    async def _active_password(self, claims: AccessTokenClaims, now: datetime) -> str:
        live = await self.auth.identity(claims, now)
        if live is None or claims.expires_at <= now:
            raise _denied()
        if not live[0].verified:
            raise ApiError(403, "email_not_verified", "Verify your email address to continue.")
        _require_supported_user(live[0])
        encoded = await self.db.scalar(
            text("SELECT password_hash FROM users WHERE id=:uid"), {"uid": claims.user_id}
        )
        if encoded is None:
            raise _denied()
        return encoded

    async def _verify_password_outside_write_lock(
        self, claims: AccessTokenClaims, password: str
    ) -> str:
        try:
            async with self.db.begin():
                encoded = await self._active_password(claims, self.clock())
        except (OSError, SQLAlchemyError):
            raise _unavailable() from None
        if not await run_hash_work(verify_password, password, encoded):
            raise ApiError(422, "invalid_deletion_password", "The password was not accepted.")
        return encoded

    async def request(
        self, actor: CurrentUser, access: str | None, password: str, *, confirmed: bool
    ) -> None:
        """Stage 1: verify password and queue a nonce-only confirmation email."""
        claims = await self._validate_actor(actor, access, confirmed=confirmed)
        expected_hash = await self._verify_password_outside_write_lock(claims, password)

        intent = DeletionConfirmationIntent(generate_opaque_token())
        raw_token = derive_deletion_token(self._delivery_key, intent.nonce)
        digest = digest_opaque_token(raw_token)
        try:
            async with self.db.begin():
                await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
                uid = claims.user_id
                if not await self.db.scalar(
                    text("SELECT true FROM users WHERE id=:uid FOR UPDATE"), {"uid": uid}
                ):
                    raise _denied()
                locked_at = await self.db.scalar(text("SELECT clock_timestamp()"))
                if await self._active_password(claims, locked_at) != expected_hash:
                    raise ApiError(409, "credential_changed", "Sign in again to confirm deletion.")
                # Revoke any earlier pending confirmation token for this user.
                await self.db.execute(
                    text("""
                        UPDATE auth_tokens
                        SET revoked_at = :at
                        WHERE user_id = :uid
                          AND purpose = 'account_deletion'
                          AND consumed_at IS NULL
                          AND revoked_at IS NULL
                    """),
                    {"uid": uid, "at": locked_at},
                )
                expiry = opaque_token_expires_at("account_deletion", issued_at=locked_at)
                await self.db.execute(
                    text("""
                        INSERT INTO auth_tokens (digest, user_id, purpose, expires_at)
                        VALUES (:digest, :uid, 'account_deletion', :expiry)
                    """),
                    {"digest": digest, "uid": uid, "expiry": expiry},
                )
                await enqueue_deletion_confirmation(self.db, intent)
        except (OSError, SQLAlchemyError):
            raise _unavailable() from None

    async def confirm(
        self,
        actor: CurrentUser,
        access: str | None,
        password: str,
        token: str,
        *,
        confirmed: bool,
    ) -> DeletionStatus:
        """Stage 2: consume the single-use token and erase the account in one transaction."""
        claims = await self._validate_actor(actor, access, confirmed=confirmed)
        try:
            digest = digest_opaque_token(token)
        except ValueError:
            raise _invalid_confirmation() from None
        expected_hash = await self._verify_password_outside_write_lock(claims, password)

        try:
            async with self.db.begin():
                return await self._confirm_locked(claims, expected_hash, digest)
        except (OSError, SQLAlchemyError):
            raise _unavailable() from None

    async def _confirm_locked(
        self, claims: AccessTokenClaims, expected_hash: str, digest: str
    ) -> DeletionStatus:
        uid = claims.user_id
        params = {"uid": uid}
        await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
        if not await self.db.scalar(
            text("SELECT true FROM users WHERE id=:uid FOR UPDATE"), params
        ):
            raise _denied()
        locked_at = await self.db.scalar(text("SELECT clock_timestamp()"))
        if await self._active_password(claims, locked_at) != expected_hash:
            raise ApiError(409, "credential_changed", "Sign in again to confirm deletion.")

        # Atomically verify and consume the single-use confirmation token.
        consumed = await self.db.scalar(
            text("""
                UPDATE auth_tokens
                SET consumed_at = :at
                WHERE digest = :digest
                  AND user_id = :uid
                  AND purpose = 'account_deletion'
                  AND consumed_at IS NULL
                  AND revoked_at IS NULL
                  AND expires_at > :at
                RETURNING true
            """),
            {"digest": digest, "uid": uid, "at": locked_at},
        )
        if consumed is not True:
            raise _invalid_confirmation()

        if await self.db.scalar(
            text("SELECT EXISTS(SELECT 1 FROM admin_audit_events WHERE admin_id=:uid)"),
            params,
        ):
            raise _blocked()
        if await self.db.scalar(
            text("SELECT EXISTS(SELECT 1 FROM opportunities WHERE owner_id=:uid)"),
            params,
        ):
            raise ApiError(
                409,
                "owner_has_opportunities",
                "Accounts that own opportunities cannot be deleted.",
            )
        pending = await self.db.scalars(
            text("""
                SELECT dispatch_started FROM outbox_events
                WHERE subject_id=:uid AND outcome IS NULL
                ORDER BY event_key FOR UPDATE
            """),
            params,
        )
        if any(pending):
            raise _blocked()

        objects = await self.prepare(self.db, uid)
        if any(not isinstance(object_id, UUID) for object_id in objects):
            raise _blocked()
        for object_id in dict.fromkeys(objects):
            await self.enqueue_file_erasure(self.db, object_id)

        await self.auth.revoke_account_credentials(uid, locked_at)
        erased = await self.db.scalar(
            text("DELETE FROM users WHERE id=:uid RETURNING true"), params
        )
        if erased is not True:
            raise _blocked()
        await self.db.execute(
            text("INSERT INTO account_erasure_log (id, occurred_at) VALUES (:id, :at)"),
            {"id": uuid4(), "at": locked_at},
        )
        if objects:
            return "deletion_in_progress"
        cv = await read_cv_erasure_obligations(self.db, uid)
        return "deleted" if cv.tracked_obligations_clear else "deletion_in_progress"


class DeletionRequestBody(AuthBody):
    confirmed: StrictBool
    password: SecretStr


class DeletionConfirmBody(AuthBody):
    confirmed: StrictBool
    password: SecretStr
    token: SecretStr


def account_deletion_confirmation_router(
    sessions: async_sessionmaker[AsyncSession],
    tokens: AccessTokenConfig,
    delivery_key: bytes,
    transport: BrowserTransport,
    prepare: PrepareErasure,
    enqueue_file_erasure: EnqueueFileErasure,
) -> APIRouter:
    """Review-only factory for two-stage N-05 deletion. Not mounted in main.py."""
    _require_delivery_key(delivery_key)
    router = APIRouter(prefix="/auth/account-deletions", tags=["authentication"])

    @router.post(
        "/requests",
        status_code=202,
        responses=error_responses(401, 403, 409, 422, 503),
    )
    async def request_deletion(
        data: DeletionRequestBody,
        request: Request,
        response: Response,
        actor: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, str]:
        transport.check_request(request)
        async with sessions() as db:
            await AccountDeletionConfirmation(
                db, tokens, delivery_key, prepare, enqueue_file_erasure
            ).request(
                actor,
                bearer_token(request),
                data.password.get_secret_value(),
                confirmed=data.confirmed,
            )
        response.headers["Cache-Control"] = "no-store"
        return {"status": "confirmation_sent"}

    @router.post(
        "/confirm",
        status_code=201,
        responses=error_responses(401, 403, 409, 422, 503)
        | {
            202: {
                "description": "Database erasure committed; external erasure obligations remain."
            }
        },
    )
    async def confirm_deletion(
        data: DeletionConfirmBody,
        request: Request,
        response: Response,
        actor: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, DeletionStatus]:
        transport.check_request(request)
        async with sessions() as db:
            status = await AccountDeletionConfirmation(
                db, tokens, delivery_key, prepare, enqueue_file_erasure
            ).confirm(
                actor,
                bearer_token(request),
                data.password.get_secret_value(),
                data.token.get_secret_value(),
                confirmed=data.confirmed,
            )
        response.status_code = 202 if status == "deletion_in_progress" else 201
        response.headers["Cache-Control"] = "no-store"
        transport.clear_refresh(response)
        return {"status": status}

    return router
