"""Recipient-only notification API. Mounted explicitly by integration tests."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictBool

from app.auth.current_user import CurrentUser, get_current_user
from app.errors import FieldError, error_responses, validation_error
from app.notifications.models import (
    Category,
    Notification,
    NotificationCursor,
    NotificationPreference,
)
from app.notifications.service import MAX_PAGE_SIZE, NotificationService


class InboxCursor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50
    after_time: AwareDatetime | None = None
    after_id: UUID | None = None


class InboxPage(BaseModel):
    items: tuple[Notification, ...]


class PreferenceList(BaseModel):
    items: tuple[NotificationPreference, ...]


class UnreadCount(BaseModel):
    count: int


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


def _recipient(
    response: Response, actor: Annotated[CurrentUser, Depends(get_current_user)]
) -> CurrentUser:
    response.headers["Cache-Control"] = "no-store"
    return actor


Actor = Annotated[CurrentUser, Depends(_recipient)]


def create_notification_router(service: NotificationService) -> APIRouter:
    router = APIRouter(
        prefix="/notifications",
        tags=["notifications"],
        responses=error_responses(401, 403, 422, 503),
    )

    @router.get("")
    async def inbox(query: Annotated[InboxCursor, Query()], actor: Actor) -> InboxPage:
        if (query.after_time is None) != (query.after_id is None):
            raise validation_error(
                [
                    FieldError(
                        field="after",
                        code="incomplete_cursor",
                        message="Supply both cursor fields.",
                    )
                ]
            )
        after = (
            NotificationCursor(query.after_time, query.after_id)
            if query.after_id is not None
            else None
        )
        return InboxPage(items=await service.list_inbox(actor, limit=query.limit, after=after))

    @router.get("/unread-count")
    async def unread(actor: Actor) -> UnreadCount:
        return UnreadCount(count=await service.unread_count(actor))

    @router.put("/{notification_id}/read", responses=error_responses(404))
    async def mark_read(notification_id: UUID, actor: Actor) -> Notification:
        return await service.mark_read(actor, notification_id)

    @router.get("/preferences")
    async def preferences(actor: Actor) -> PreferenceList:
        return PreferenceList(items=await service.get_preferences(actor))

    @router.put("/preferences/{category}", responses=error_responses(404))
    async def set_preference(
        category: Category, data: PreferenceUpdate, actor: Actor
    ) -> NotificationPreference:
        await service.set_preference(actor, category, data.enabled)
        return NotificationPreference(category, data.enabled)

    return router
