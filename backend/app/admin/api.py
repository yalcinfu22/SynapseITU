"""Review-only admin API. Application composition supplies the session factory."""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.admin.authorization import require_admin
from app.admin.manual_verification import VerificationQueue
from app.admin.moderation_api import moderation_router
from app.admin.moderation_storage import EnqueueNotification
from app.admin.remaining_api import remaining_admin_router
from app.admin.schemas import (
    AuditFilter,
    AuditPage,
    AuditRecord,
    RoleChange,
    Setting,
    SettingChange,
    SettingsPage,
    SuspensionChange,
    UsersPage,
)
from app.admin.service import AdminSettingsService
from app.admin.storage import AdminStore
from app.admin.user_models import ManagedUser, UserQuery
from app.admin.user_service import UserManagementService
from app.auth.current_user import CurrentUser, Role, get_current_user
from app.auth.tokens import AccessTokenConfig
from app.db import AsyncSession
from app.errors import error_responses


def active_admin(
    response: Response, actor: Annotated[CurrentUser, Depends(get_current_user)]
) -> CurrentUser:
    require_admin(actor)
    response.headers["Cache-Control"] = "no-store"
    return actor


Admin = Annotated[CurrentUser, Depends(active_admin)]


def create_admin_router(
    sessions: async_sessionmaker[AsyncSession],
    *,
    moderation: AccessTokenConfig | None = None,
    enqueue_notification: EnqueueNotification | None = None,
    operations: AccessTokenConfig | None = None,
    verification_queue: VerificationQueue | None = None,
    usage_enabled: bool = False,
) -> APIRouter:
    router = APIRouter(
        prefix="/admin",
        tags=["administration"],
        dependencies=[Depends(active_admin)],
        responses=error_responses(401, 403, 422, 503),
    )

    async def repository() -> AsyncIterator[AdminStore]:
        async with sessions() as db:
            yield AdminStore(db)

    Store = Annotated[AdminStore, Depends(repository)]

    @router.get("/users")
    async def users(
        actor: Admin,
        store: Store,
        search: Annotated[str | None, Query(max_length=254)] = None,
        role: Role | None = None,
        verified: bool | None = None,
        suspended: bool | None = None,
        after: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> UsersPage:
        query = UserQuery(
            search=search,
            role=role,
            verified=verified,
            suspended=suspended,
            after=after,
            limit=limit,
        )
        return UsersPage(items=list(await UserManagementService(store).list_users(actor, query)))

    @router.patch("/users/{user_id}/role", responses=error_responses(404, 409))
    async def change_role(
        user_id: UUID, data: RoleChange, actor: Admin, store: Store
    ) -> ManagedUser:
        return await UserManagementService(store).change_role(
            actor, user_id, data.role, confirmed=data.confirmed
        )

    @router.patch("/users/{user_id}/suspension", responses=error_responses(404, 409))
    async def change_suspension(
        user_id: UUID, data: SuspensionChange, actor: Admin, store: Store
    ) -> ManagedUser:
        service = UserManagementService(store)
        operation = service.suspend if data.suspended else service.reactivate
        return await operation(actor, user_id, confirmed=data.confirmed)

    @router.get("/settings")
    async def settings(actor: Admin, store: Store) -> SettingsPage:
        values = await AdminSettingsService(store).get_settings(actor)
        return SettingsPage(items=[Setting(key=k, value=v) for k, v in values.items()])

    @router.patch("/settings/{key}")
    async def set_setting(key: str, data: SettingChange, actor: Admin, store: Store) -> Setting:
        await AdminSettingsService(store).set_setting(actor, key, data.value)
        return Setting(key=key, value=data.value)

    @router.get("/audit-events")
    async def audit_events(criteria: Annotated[AuditFilter, Query()], store: Store) -> AuditPage:
        rows = await store.audit_events(**criteria.model_dump())
        return AuditPage(items=[AuditRecord.model_validate(row) for row in rows])

    @router.get("/audit-events/{event_id}", responses=error_responses(404))
    async def audit_event(event_id: UUID, store: Store) -> AuditRecord:
        return AuditRecord.model_validate(await store.audit_event(event_id))

    if moderation is not None:
        if enqueue_notification is None:
            raise ValueError("Moderation requires the outbox notification writer.")
        router.include_router(
            moderation_router(sessions, moderation, active_admin, enqueue_notification)
        )
    if operations is not None:
        router.include_router(
            remaining_admin_router(
                sessions,
                operations,
                active_admin,
                queue=verification_queue,
                usage_enabled=usage_enabled,
            )
        )
    return router
