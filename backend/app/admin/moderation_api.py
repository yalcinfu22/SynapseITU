"""Review-only moderation endpoints using the administration router and access guard."""

from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.admin.moderation import MAX_REPORT_PAGE_SIZE, ModerationService
from app.admin.moderation_models import (
    ModerationResult,
    ReportCursor,
    ReportDetails,
    ReportQueueItem,
    ReportStatus,
    ReportTarget,
)
from app.admin.moderation_storage import EnqueueNotification, PostgresModeration
from app.auth.current_user import CurrentUser, bearer_token
from app.auth.tokens import AccessTokenConfig, InvalidAccessToken, validate_access_token
from app.db import AsyncSession
from app.errors import ApiError, FieldError, error_responses, validation_error


class ReportPage(BaseModel):
    items: list[ReportQueueItem]


class ReportResolution(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["hide", "remove", "warn", "suspend", "dismiss"]
    confirmed: bool


def moderation_router(
    sessions: async_sessionmaker[AsyncSession],
    config: AccessTokenConfig,
    admin_dependency: Callable[..., CurrentUser],
    enqueue_notification: EnqueueNotification,
) -> APIRouter:
    router = APIRouter(prefix="/reports", tags=["moderation"])
    Admin = Annotated[CurrentUser, Depends(admin_dependency)]

    @router.get("")
    async def queue(
        actor: Admin,
        limit: Annotated[int, Query(ge=1, le=MAX_REPORT_PAGE_SIZE)] = 25,
        status: ReportStatus = "open",
        target: ReportTarget | None = None,
        after_id: UUID | None = None,
        after_created_at: AwareDatetime | None = None,
    ) -> ReportPage:
        if (after_id is None) != (after_created_at is None):
            raise validation_error(
                [
                    FieldError(
                        field="after_id",
                        code="invalid_cursor",
                        message="Supply both report cursor fields.",
                    )
                ]
            )
        after = ReportCursor(after_created_at, after_id) if after_id and after_created_at else None
        async with sessions() as db:
            items = await ModerationService(PostgresModeration(db)).list_reports(
                actor, limit=limit, after=after, status=status, target=target
            )
        return ReportPage(items=list(items))

    @router.get("/{report_id}", responses=error_responses(404))
    async def detail(report_id: UUID, actor: Admin) -> ReportDetails:
        async with sessions() as db:
            return await ModerationService(PostgresModeration(db)).get_report(actor, report_id)

    @router.patch("/{report_id}/resolution", responses=error_responses(404, 409))
    async def resolve(
        report_id: UUID, body: ReportResolution, actor: Admin, request: Request
    ) -> ModerationResult:
        if not body.confirmed:
            raise validation_error(
                [
                    FieldError(
                        field="confirmed",
                        code="confirmation_required",
                        message="Confirm the moderation action.",
                    )
                ]
            )
        token = bearer_token(request)
        try:
            claims = validate_access_token(token, config) if token else None
        except InvalidAccessToken:
            claims = None
        if claims is None or claims.user_id != actor.id:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        async with sessions() as db:
            return await ModerationService(
                PostgresModeration(db, claims, enqueue_notification)
            ).resolve_report(actor, report_id, body.action)

    return router
