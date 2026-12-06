"""Credential and session transitions. Each write transaction ends before a result escapes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from app.auth.current_user import CurrentUser
from app.auth.hash_work import run_hash_work
from app.auth.passwords import verify_password
from app.auth.registration import normalize_email
from app.auth.tokens import (
    AccessTokenClaims,
    AccessTokenConfig,
    InvalidAccessToken,
    create_access_token,
    digest_opaque_token,
    generate_opaque_token,
    validate_access_token,
)
from app.errors import ApiError

if TYPE_CHECKING:
    from app.auth.storage import SqlAuthRepository

# Reviewed Argon2id profile, generated from a discarded random input. Never an account credential.
_DUMMY_HASH = "$argon2id$v=19$m=19456,t=2,p=1$neGUPRpMXx2N2knNA8xAZQ$poZimrvUp9GEpYc5KUg5OwxQr2JYQ+QvVfMM7T2viJA"


@dataclass(frozen=True)
class SessionPolicy:
    """Provisional absolute expiry and logout scope, pending UC-02 review."""

    lifetime: timedelta = timedelta(days=7)
    logout_all: bool = True

    def __post_init__(self) -> None:
        if self.lifetime <= timedelta(0) or type(self.logout_all) is not bool:
            raise ValueError("Invalid session policy.")


DEFAULT_SESSION_POLICY = SessionPolicy()


@dataclass(frozen=True)
class Credential:
    user_id: UUID
    password_hash: str = field(repr=False)


@dataclass(frozen=True)
class RefreshState:
    session_id: UUID
    user: CurrentUser
    session_expiry: datetime
    token_expiry: datetime
    spent: bool
    revoked: bool


@dataclass(frozen=True, repr=False)
class TokenPair:
    access_token: str
    refresh_token: str
    session_id: UUID


def _denied() -> ApiError:
    return ApiError(401, "not_authenticated", "Log in to continue.")


def _refresh_digest(raw: str) -> str:
    try:
        return digest_opaque_token(raw)
    except ValueError:
        pass
    raise _denied()


def _bad_login() -> ApiError:
    return ApiError(401, "invalid_credentials", "Invalid email or password.")


def _now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        repository: SqlAuthRepository,
        config: AccessTokenConfig,
        *,
        policy: SessionPolicy = DEFAULT_SESSION_POLICY,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.repo = repository
        self.config = config
        self.policy = policy
        self.clock = clock

    def _issue(self, user_id: UUID, session_id: UUID, now: datetime) -> tuple[UUID, TokenPair, str]:
        jti = uuid4()
        refresh = generate_opaque_token()
        access = create_access_token(user_id, self.config, now=now, token_id=jti)
        return jti, TokenPair(access, refresh, session_id), digest_opaque_token(refresh)

    def _claims(self, access: str) -> AccessTokenClaims:
        try:
            return validate_access_token(access, self.config, now=self.clock())
        except InvalidAccessToken:
            pass
        raise _denied()

    async def login(self, email: str, password: str) -> TokenPair:
        try:
            normalized = normalize_email(email)
        except ApiError:
            normalized = ""  # Impossible stored identity; still do the lookup and hash work.
        async with self.repo.transaction():
            credential = await self.repo.credentials(normalized)
        valid = await run_hash_work(
            verify_password, password, credential.password_hash if credential else _DUMMY_HASH
        )
        if not valid or credential is None:
            raise _bad_login()
        async with self.repo.transaction():
            account = await self.repo.lock_account(credential.user_id, normalized)
            if account is None or account[1] != credential.password_hash:
                raise _bad_login()
            user, _ = account
            if user.suspended:
                raise ApiError(403, "account_suspended", "This account is suspended.")
            now = self.clock()
            sid = uuid4()
            jti, pair, digest = self._issue(user.id, sid, now)
            await self.repo.open_session(user.id, sid, jti, now + self.policy.lifetime, digest)
        return pair

    async def retire_browser_session(self, raw: str) -> None:
        """Explicit login replaces only the family held by this browser."""
        async with self.repo.transaction():
            state = await self.repo.lock_refresh(_refresh_digest(raw))
            if state is not None and not state.revoked:
                await self.repo.revoke(state.session_id, self.clock())

    async def refresh(self, raw: str, *, expected_session: UUID | None = None) -> TokenPair:
        digest = _refresh_digest(raw)
        async with self.repo.transaction():
            state = await self.repo.lock_refresh(digest)
            _check_binding(state, expected_session)
            if state is not None and not state.revoked:
                now = self.clock()
                if (
                    state.spent
                    or now >= min(state.token_expiry, state.session_expiry)
                    or state.user.suspended
                ):
                    await self.repo.revoke(state.session_id, now)
                else:
                    jti, pair, successor = self._issue(state.user.id, state.session_id, now)
                    await self.repo.rotate(state, digest, successor, jti, now)
                    return pair
        # A replay must commit the family revocation before the HTTP denial.
        raise _denied()

    async def resolve(self, access: str) -> CurrentUser:
        claims = self._claims(access)
        async with self.repo.transaction():
            result = await self.repo.identity(claims, self.clock())
        if result is None:
            raise _denied()
        user, session_expiry = result
        if self.clock() >= min(claims.expires_at, session_expiry):
            raise _denied()
        return user

    async def logout(self, refresh: str, *, expected_session: UUID | None = None) -> None:
        digest = _refresh_digest(refresh)
        async with self.repo.transaction():
            state = await self.repo.lock_refresh(digest)
            _check_binding(state, expected_session)
            if state is None or state.revoked:
                raise _denied()
            now = self.clock()
            if state.spent or now >= min(state.token_expiry, state.session_expiry):
                await self.repo.revoke(state.session_id, now)
            else:
                if self.policy.logout_all:
                    await self.repo.revoke_all(state.user.id, now)
                else:
                    await self.repo.revoke(state.session_id, now)
                return
        raise _denied()


def _check_binding(state: RefreshState | None, expected: UUID | None) -> None:
    if state is not None and expected is not None and state.session_id != expected:
        raise ApiError(409, "browser_session_changed", "Select the browser account again.")
