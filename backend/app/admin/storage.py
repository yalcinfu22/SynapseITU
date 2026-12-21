"""Request-scoped PostgreSQL repositories for administration (ADR-0003)."""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.manual_verification import ManualVerificationRequest
from app.admin.models import AdminAuditEvent, SettingsAuditEvent, SettingValue
from app.admin.repository import SettingsWriteError
from app.admin.user_models import ManagedUser, UserQuery
from app.admin.user_repository import UserChangeConflict, UserWriteError
from app.auth.storage import SqlAuthRepository
from app.errors import ApiError, FieldError, validation_error
from app.outbox import VERIFICATION_TOPIC, close_exhausted_verifications

_USER = """id, name, email, role, verified_at IS NOT NULL AS verified,
           suspended_at IS NOT NULL AS suspended"""
_AUDIT = "id, admin_id, action, target_type, target_ref, occurred_at, details"


class SessionSettings:
    """Open a fresh settings snapshot for each feature decision."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def read_settings(self, keys: Sequence[str]) -> dict[str, SettingValue]:
        async with self._sessions() as db:
            return await AdminStore(db).read_settings(keys)


class AdminStore:
    def __init__(self, db: AsyncSession):
        self.db = db

    @asynccontextmanager
    async def _transaction(
        self,
        rollback_error: type[SettingsWriteError | UserWriteError] | None = None,
    ) -> AsyncIterator[None]:
        committing = False
        try:
            async with self.db.begin():
                yield
                committing = True
            return
        except (SQLAlchemyError, OSError):
            pass
        if rollback_error is not None and not committing:
            raise rollback_error()
        raise ApiError(503, "admin_store_unavailable", "Administration is temporarily unavailable.")

    async def _lock_active_admin(self, admin_id: UUID) -> bool:
        active = await self.db.scalar(
            text("""
            SELECT role='admin' AND suspended_at IS NULL FROM users WHERE id=:id FOR NO KEY UPDATE
        """),
            {"id": admin_id},
        )
        return active is True

    async def _append(self, event: AdminAuditEvent) -> None:
        await self.db.execute(
            text("""
            INSERT INTO admin_audit_events (id, admin_id, action, target_type, target_ref, occurred_at)
            VALUES (:id, :admin_id, :action, :target_type, :target_ref, :occurred_at)
        """),
            {
                "id": uuid4(),
                "admin_id": event.admin_id,
                "action": event.action,
                "target_type": event.target_type,
                "target_ref": event.target_ref,
                "occurred_at": event.occurred_at,
            },
        )

    async def _ensure_active_admin_remains(self, admin_id: UUID) -> None:
        remaining = await self.db.scalar(
            text("""
            SELECT EXISTS(SELECT 1 FROM users WHERE id<>:id AND role='admin' AND suspended_at IS NULL)
            """),
            {"id": admin_id},
        )
        if not remaining:
            raise UserChangeConflict("last_active_admin")

    async def read_settings(self, keys: Sequence[str]) -> dict[str, SettingValue]:
        statement = text("SELECT key, value FROM app_settings WHERE key IN :keys").bindparams(
            bindparam("keys", expanding=True)
        )
        async with self._transaction():
            return dict((await self.db.execute(statement, {"keys": list(keys)})).tuples().all())

    async def set_with_audit(self, value: SettingValue, audit: SettingsAuditEvent) -> None:
        async with self._transaction(SettingsWriteError):
            if not await self._lock_active_admin(audit.admin_id):
                raise ApiError(403, "forbidden", "Administrator access is required.")
            await self.db.execute(
                text("""
                INSERT INTO app_settings (key, value, updated_at) VALUES (:key, CAST(:value AS jsonb), :at)
                ON CONFLICT (key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
            """),
                {"key": audit.target_ref, "value": json.dumps(value), "at": audit.occurred_at},
            )
            await self._append(audit)

    async def list_users(self, query: UserQuery) -> tuple[ManagedUser, ...]:
        filters = []
        params = {"limit": query.limit}
        for key, predicate in (
            ("role", "role=:role"),
            ("verified", "(verified_at IS NOT NULL)=:verified"),
            ("suspended", "(suspended_at IS NOT NULL)=:suspended"),
            ("after", "id>:after"),
            (
                "search",
                "(strpos(lower(name), lower(:search))>0 OR strpos(lower(email), lower(:search))>0)",
            ),
        ):
            value = getattr(query, key)
            if value is not None:
                filters.append(predicate)
                params[key] = value
        where = " AND ".join(filters) or "TRUE"
        async with self._transaction():
            rows = await self.db.execute(
                text(f"SELECT {_USER} FROM users WHERE {where} ORDER BY id LIMIT :limit"), params
            )
            return tuple(ManagedUser(**row) for row in rows.mappings())

    async def get_user(self, user_id: UUID) -> ManagedUser | None:
        async with self._transaction():
            row = (
                (
                    await self.db.execute(
                        text(f"SELECT {_USER} FROM users WHERE id=:id"), {"id": user_id}
                    )
                )
                .mappings()
                .one_or_none()
            )
            return ManagedUser(**row) if row else None

    async def update_with_audit(
        self, previous: ManagedUser, updated: ManagedUser, event: AdminAuditEvent
    ) -> ManagedUser:
        async with self._transaction(UserWriteError):
            # All membership writers take this transaction lock before locking users.
            await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
            if not await self._lock_active_admin(event.admin_id):
                raise UserChangeConflict("actor_inactive")
            params = {"id": previous.id}
            row = (
                (
                    await self.db.execute(
                        text(f"SELECT {_USER} FROM users WHERE id=:id FOR NO KEY UPDATE"), params
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None or (row["role"], row["suspended"]) != (
                previous.role,
                previous.suspended,
            ):
                raise UserChangeConflict("target_changed")
            if (
                previous.role == "admin"
                and not previous.suspended
                and (updated.role != "admin" or updated.suspended)
            ):
                await self._ensure_active_admin_remains(previous.id)
            if updated.suspended != previous.suspended:
                if updated.suspended:
                    await SqlAuthRepository(self.db).revoke_account_credentials(
                        previous.id, event.occurred_at
                    )
                assignment = "suspended_at=:value"
                params["value"] = event.occurred_at if updated.suspended else None
            else:
                assignment = "role=:value"
                params["value"] = updated.role
            result = await self.db.execute(
                text(f"UPDATE users SET {assignment} WHERE id=:id RETURNING {_USER}"), params
            )
            changed = ManagedUser(**result.mappings().one())
            await self._append(event)
        return changed

    async def manual_verification_requests(
        self, *, after: str | None, limit: int
    ) -> list[ManualVerificationRequest]:
        async with self._transaction():
            rows = await self.db.execute(
                text("""
                    SELECT o.event_key AS request_id,u.id AS user_id,u.name,u.email,
                           o.finished_at AS failed_at
                    FROM outbox_events o JOIN users u ON u.id=o.subject_id
                    WHERE o.topic=:topic AND o.outcome='exhausted' AND o.attempt_count=4
                      AND u.verified_at IS NULL AND u.suspended_at IS NULL
                      AND u.role IN ('student','owner')
                      AND (CAST(:after AS text) IS NULL OR o.event_key > :after)
                    ORDER BY o.event_key LIMIT :limit
                """),
                {"topic": VERIFICATION_TOPIC, "after": after, "limit": limit},
            )
            return [ManualVerificationRequest(**row) for row in rows.mappings()]

    async def decide_manual_verification(
        self, admin_id: UUID, request_id: str, *, approved: bool
    ) -> None:
        async with self._transaction():
            # Same lock order as role/suspension changes; user before outbox rows.
            await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
            if not await self._lock_active_admin(admin_id):
                raise ApiError(403, "forbidden", "Administrator access is required.")
            params = {"key": request_id, "topic": VERIFICATION_TOPIC}
            subject = await self.db.scalar(
                text("""
                    SELECT subject_id FROM outbox_events WHERE event_key=:key
                    AND topic=:topic AND outcome='exhausted' AND attempt_count=4
                """),
                params,
            )
            if subject is None:
                raise ApiError(409, "verification_request_closed", "Request is no longer pending.")
            user = (
                (
                    await self.db.execute(
                        text("""
                        SELECT id,email FROM users WHERE id=:id AND verified_at IS NULL
                        AND suspended_at IS NULL AND role IN ('student','owner')
                        FOR NO KEY UPDATE
                    """),
                        {"id": subject},
                    )
                )
                .mappings()
                .one_or_none()
            )
            if user is None:
                raise ApiError(409, "verification_request_closed", "Request is no longer pending.")
            # Recheck the exact request after obtaining the account lock.
            pending = await self.db.scalar(
                text("""
                    SELECT true FROM outbox_events WHERE event_key=:key AND topic=:topic
                      AND outcome='exhausted' AND attempt_count=4 AND subject_id=:id FOR UPDATE
                """),
                {**params, "id": subject},
            )
            if not pending:
                raise ApiError(409, "verification_request_closed", "Request is no longer pending.")
            now = datetime.now(UTC)
            if approved:
                domain = user["email"].rpartition("@")[2].lower()
                institution = await self.db.scalar(
                    text("""
                        SELECT institution_id FROM institution_domains
                        WHERE :domain=domain OR right(:domain,length(domain)+1)='.'||domain
                        ORDER BY length(domain) DESC LIMIT 1 FOR SHARE
                    """),
                    {"domain": domain},
                )
                if institution is None:
                    raise ApiError(
                        409, "domain_not_allowed", "Institutional domain is not allowed."
                    )
                await self.db.execute(
                    text(
                        "UPDATE users SET verified_at=:now,institution_id=:institution WHERE id=:id"
                    ),
                    {"now": now, "institution": institution, "id": subject},
                )
                await self.db.execute(
                    text("""
                        UPDATE auth_tokens SET consumed_at=:now WHERE user_id=:id
                        AND purpose='verify' AND consumed_at IS NULL
                    """),
                    {"now": now, "id": subject},
                )
            # Approval or denial closes this account's existing exhausted requests.
            await close_exhausted_verifications(self.db, subject)
            await self._append(
                AdminAuditEvent(
                    admin_id=admin_id,
                    target_ref=str(subject),
                    occurred_at=now,
                    action="verification.approve" if approved else "verification.deny",
                    target_type="user",
                )
            )

    async def audit_events(
        self,
        *,
        action: str | None,
        admin_id: UUID | None,
        target_ref: str | None,
        since: datetime | None,
        until: datetime | None,
        before: UUID | None,
        limit: int,
    ) -> Sequence[RowMapping]:
        params = {"limit": limit}
        filters = []
        for key, value, clause in (
            ("action", action, "action=:action"),
            ("admin_id", admin_id, "admin_id=:admin_id"),
            ("target_ref", target_ref, "target_ref=:target_ref"),
            ("since", since, "occurred_at>=:since"),
            ("until", until, "occurred_at<:until"),
            (
                "before",
                before,
                "(occurred_at,id)<(SELECT occurred_at,id FROM admin_audit_events WHERE id=:before)",
            ),
        ):
            if value is not None:
                filters.append(clause)
                params[key] = value
        where = " AND ".join(filters) or "TRUE"
        async with self._transaction():
            rows = await self.db.execute(
                text(
                    f"SELECT {_AUDIT} FROM admin_audit_events WHERE {where} ORDER BY occurred_at DESC,id DESC LIMIT :limit"
                ),
                params,
            )
            events = rows.mappings().all()
            if not events and before is not None:
                exists = await self.db.scalar(
                    text("SELECT EXISTS (SELECT 1 FROM admin_audit_events WHERE id=:before)"),
                    {"before": before},
                )
                if not exists:
                    raise validation_error(
                        [
                            FieldError(
                                field="before",
                                code="invalid_cursor",
                                message="Unknown audit event.",
                            )
                        ]
                    )
            return events

    async def audit_event(self, event_id: UUID) -> RowMapping:
        async with self._transaction():
            row = (
                (
                    await self.db.execute(
                        text(f"SELECT {_AUDIT} FROM admin_audit_events WHERE id=:id"),
                        {"id": event_id},
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ApiError(404, "audit_event_not_found", "Audit event not found.")
            return row
