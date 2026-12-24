"""FR-09 self-service deletion. Module owners supply erasure and confirmation policies."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import SecretStr, StrictBool
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.api import AuthBody, BrowserTransport
from app.auth.current_user import CurrentUser, bearer_token, get_current_user
from app.auth.hash_work import run_hash_work
from app.auth.passwords import verify_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import (
    AccessTokenClaims,
    AccessTokenConfig,
    InvalidAccessToken,
    validate_access_token,
)
from app.errors import ApiError, error_responses
from app.profiles.cv_erasure import read_cv_erasure_obligations

DeletionStatus = Literal["deleted", "deletion_in_progress"]


class PrepareErasure(Protocol):
    async def __call__(self, db: AsyncSession, user_id: UUID) -> tuple[UUID, ...]:
        """In this transaction, apply approved module policies or raise deletion_blocked.

        Return private, immutable storage object IDs that survive removal of their owner
        metadata. Implementations must coordinate writers and make no external calls.
        """


class EnqueueFileErasure(Protocol):
    """Durable job writer supplied by the outbox owner. It joins the caller's transaction."""

    async def __call__(self, db: AsyncSession, object_id: UUID) -> None: ...


class StageConfirmation(Protocol):
    async def __call__(self, db: AsyncSession, user_id: UUID) -> None:
        """Apply an approved confirmation policy or block deletion.

        Never send from this transaction, retain a deleted address in a job, or
        stage a notice that the same transaction makes inaccessible.
        """


class DeletionStore(Protocol):
    async def password_hash(self, claims: AccessTokenClaims, now: datetime) -> str: ...

    async def erase(self, claims: AccessTokenClaims, expected_hash: str) -> DeletionStatus: ...


def _denied() -> ApiError:
    return ApiError(401, "not_authenticated", "Log in to continue.")


def _blocked() -> ApiError:
    return ApiError(409, "deletion_blocked", "Account deletion needs further review.")


def _unavailable() -> ApiError:
    return ApiError(503, "deletion_unavailable", "Account deletion is temporarily unavailable.")


def _require_supported_user(user: CurrentUser) -> None:
    if user.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    if user.role not in {"student", "owner"}:
        # UC-20 excludes the Admin role. All admin erasure needs a reviewed governance flow.
        raise _blocked()


class AccountDeletion:
    def __init__(
        self,
        store: DeletionStore,
        tokens: AccessTokenConfig,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.store = store
        self.tokens = tokens
        self.clock = clock

    async def delete(
        self, actor: CurrentUser, access: str | None, password: str, *, confirmed: bool
    ) -> DeletionStatus:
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
        encoded = await self.store.password_hash(claims, self.clock())
        if not await run_hash_work(verify_password, password, encoded):
            raise ApiError(422, "invalid_deletion_password", "The password was not accepted.")
        return await self.store.erase(claims, encoded)


class SqlAccountDeletion:
    """Authenticate twice and perform irreversible database changes in one transaction."""

    def __init__(
        self,
        db: AsyncSession,
        prepare: PrepareErasure,
        confirm: StageConfirmation,
        enqueue_file_erasure: EnqueueFileErasure,
    ):
        self.db = db
        self.enqueue_file_erasure = enqueue_file_erasure
        self.auth = SqlAuthRepository(db)
        self.prepare = prepare
        self.confirm = confirm

    async def _active_password(self, claims: AccessTokenClaims, now: datetime) -> str:
        live = await self.auth.identity(claims, now)
        if live is None or claims.expires_at <= now:
            raise _denied()
        _require_supported_user(live[0])
        encoded = await self.db.scalar(
            text("SELECT password_hash FROM users WHERE id=:uid"), {"uid": claims.user_id}
        )
        if encoded is None:
            raise _denied()
        return encoded

    async def password_hash(self, claims: AccessTokenClaims, now: datetime) -> str:
        try:
            async with self.db.begin():
                return await self._active_password(claims, now)
        except (OSError, SQLAlchemyError):
            pass
        raise _unavailable()

    async def erase(self, claims: AccessTokenClaims, expected_hash: str) -> DeletionStatus:
        try:
            async with self.db.begin():
                return await self._erase_locked(claims, expected_hash)
        except (OSError, SQLAlchemyError):
            pass
        raise _unavailable()

    async def _erase_locked(self, claims: AccessTokenClaims, expected_hash: str) -> DeletionStatus:
        uid = claims.user_id
        params = {"uid": uid}
        # Admin membership lock before the user, then credential and delivery rows.
        await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
        # Unlike credential updates, deletion must also exclude new FK references.
        # A new opportunity or audit row must not appear after the ownership checks.
        if not await self.db.scalar(
            text("SELECT true FROM users WHERE id=:uid FOR UPDATE"), params
        ):
            raise _denied()
        # Use fresh database time after potentially waiting on other writers.
        locked_at = await self.db.scalar(text("SELECT clock_timestamp()"))
        if await self._active_password(claims, locked_at) != expected_hash:
            raise ApiError(409, "credential_changed", "Sign in again to confirm deletion.")
        if await self.db.scalar(
            text("""
                SELECT EXISTS(SELECT 1 FROM admin_audit_events WHERE admin_id=:uid)
            """),
            params,
        ):
            raise _blocked()
        if await self.db.scalar(
            text("SELECT EXISTS(SELECT 1 FROM opportunities WHERE owner_id=:uid)"), params
        ):
            raise ApiError(
                409, "owner_has_opportunities", "Accounts that own opportunities cannot be deleted."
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
        # No default planner. It must control concurrent module writers and
        # handle non-FK and subjectless records before a delete can proceed.
        objects = await self.prepare(self.db, uid)
        if any(not isinstance(object_id, UUID) for object_id in objects):
            raise _blocked()
        await self.confirm(self.db, uid)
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
        # CV document cascades populate the existing recovery journal. Its worker
        # owns these files, including staged uploads and previously retired files.
        if objects:
            return "deletion_in_progress"
        cv = await read_cv_erasure_obligations(self.db, uid)
        return "deleted" if cv.tracked_obligations_clear else "deletion_in_progress"


class DeletionBody(AuthBody):
    confirmed: StrictBool
    password: SecretStr


def account_deletion_router(
    sessions: async_sessionmaker[AsyncSession],
    tokens: AccessTokenConfig,
    transport: BrowserTransport,
    prepare: PrepareErasure,
    confirm: StageConfirmation,
    enqueue_file_erasure: EnqueueFileErasure,
) -> APIRouter:
    """Deprecated review-only single-stage factory. Do NOT mount in main.py.

    Superseded by two-stage N-05 ``account_deletion_confirmation_router``."""
    router = APIRouter(prefix="/auth/account-deletions", tags=["authentication"])

    @router.post(
        "",
        status_code=201,
        responses=error_responses(401, 403, 409, 422, 503)
        | {
            202: {"description": "Database erasure committed; external erasure obligations remain."}
        },
    )
    async def delete_account(
        data: DeletionBody,
        request: Request,
        response: Response,
        actor: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, DeletionStatus]:
        transport.check_request(request)
        async with sessions() as db:
            status = await AccountDeletion(
                SqlAccountDeletion(db, prepare, confirm, enqueue_file_erasure), tokens
            ).delete(
                actor,
                bearer_token(request),
                data.password.get_secret_value(),
                confirmed=data.confirmed,
            )
        response.status_code = 202 if status == "deletion_in_progress" else 201
        response.headers["Cache-Control"] = "no-store"
        transport.clear_refresh(response)
        return {"status": status}

    return router
