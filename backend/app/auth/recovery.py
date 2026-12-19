"""Password recovery (FR-07). A retried delivery resolves the same expiring link."""

from __future__ import annotations

import base64
import hmac
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.registration import hash_new_password, normalize_email
from app.auth.tokens import digest_opaque_token, generate_opaque_token, opaque_token_expires_at
from app.errors import ApiError

if TYPE_CHECKING:
    from app.auth.storage import SqlAuthRepository


@dataclass(frozen=True)
class ResetDeliveryIntent:
    nonce: str = field(repr=False)


WriteResetIntent = Callable[[AsyncSession, ResetDeliveryIntent], Awaitable[None]]


@dataclass(frozen=True, repr=False)
class ResetDelivery:
    email: str
    token: str


def _invalid_reset() -> ApiError:
    return ApiError(422, "invalid_reset", "Request a new password reset link.")


class PasswordRecovery:
    def __init__(
        self,
        repository: SqlAuthRepository,
        delivery_key: bytes,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        if not isinstance(delivery_key, bytes) or len(delivery_key) < 32:
            raise ValueError("A dedicated reset delivery key of at least 32 bytes is required.")
        self.repo = repository
        self._delivery_key = delivery_key
        self.clock = clock

    def _token(self, intent: ResetDeliveryIntent) -> str:
        # Only the nonce is queued. A separate secret lets a trusted worker reconstruct
        # the original credential after a crash without storing it or extending its life.
        nonce_digest = bytes.fromhex(digest_opaque_token(intent.nonce))
        mac = hmac.digest(
            self._delivery_key, b"synapseitu/password-reset/v1\0" + nonce_digest, "sha256"
        )
        return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")

    async def request(self, email: str, enqueue: WriteResetIntent) -> None:
        try:
            normalized = normalize_email(email)
        except ApiError:
            normalized = ""  # Does not match a stored identity.
        intent = ResetDeliveryIntent(generate_opaque_token())
        digest = digest_opaque_token(self._token(intent))
        expiry = opaque_token_expires_at("reset", issued_at=self.clock())
        async with self.repo.transaction():
            await self.repo.schedule_reset(normalized, digest, expiry, intent, enqueue)

    async def prepare_delivery(self, intent: ResetDeliveryIntent) -> ResetDelivery | None:
        """Trusted worker only. Send after this read transaction ends."""
        token = self._token(intent)
        async with self.repo.transaction():
            email = await self.repo.reset_recipient(digest_opaque_token(token), self.clock())
        return ResetDelivery(email, token) if email is not None else None

    async def complete(self, token: str, password: str) -> None:
        try:
            digest = digest_opaque_token(token)
        except ValueError:
            digest = None
        if digest is None:
            raise _invalid_reset()
        async with self.repo.transaction():
            owner = await self.repo.active_reset_owner(digest, self.clock())
        if owner is None:
            raise _invalid_reset()

        encoded = await hash_new_password(password)
        async with self.repo.transaction():
            await self.repo.lock_user(owner)
            now = self.clock()
            if not await self.repo.consume_reset(digest, owner, now):
                raise _invalid_reset()
            await self.repo.replace_password(owner, encoded)
            await self.repo.revoke_account_credentials(owner, now)
