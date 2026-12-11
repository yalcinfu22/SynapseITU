"""Review routes for operations owned by administration."""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.admin.ai_usage import UsageReport, report_usage
from app.admin.manual_verification import (
    Decision,
    ManualVerification,
    PendingReview,
    VerificationQueue,
    unavailable,
)
from app.admin.schemas import AdminBody
from app.auth.current_user import CurrentUser, bearer_token
from app.auth.tokens import AccessTokenConfig, InvalidAccessToken, validate_access_token
from app.db import AsyncSession
from app.errors import ApiError, FieldError, error_responses, validation_error

logger = logging.getLogger(__name__)


class VerificationPage(BaseModel):
    items: list[PendingReview]


class DecisionReceipt(BaseModel):
    request_id: UUID
    decision: Decision


class DecisionBody(AdminBody):
    decision: Decision
    confirmed: bool


def remaining_admin_router(
    sessions: async_sessionmaker[AsyncSession],
    tokens: AccessTokenConfig,
    active_admin: Callable[..., CurrentUser],
    *,
    queue: VerificationQueue | None = None,
    usage_enabled: bool = False,
) -> APIRouter:
    router = APIRouter()
    Admin = Annotated[CurrentUser, Depends(active_admin)]

    @router.get("/ai-usage")
    async def usage(_: Admin, month: date | None = None) -> UsageReport:
        current = datetime.now(UTC).date().replace(day=1)
        selected = month or current
        if selected.day != 1 or selected > current:
            raise validation_error(
                [
                    FieldError(
                        field="month",
                        code="invalid_month",
                        message="Select the first day of a month up to the current month.",
                    )
                ]
            )
        if not usage_enabled:
            return UsageReport(month=selected)
        async with sessions() as db:
            return await report_usage(db, selected)

    @router.get("/verification-requests")
    async def pending(
        _: Admin,
        after: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> VerificationPage:
        if queue is None:
            raise unavailable()
        try:
            async with sessions() as db, db.begin():
                await db.execute(text("SET TRANSACTION READ ONLY"))
                return VerificationPage(items=await queue.list_pending(db, after, limit))
        except (OSError, SQLAlchemyError):
            logger.warning("Could not read manual verification requests")
        raise unavailable()

    @router.get("/verification-requests/{request_id}", responses=error_responses(404))
    async def detail(request_id: UUID, _: Admin) -> PendingReview:
        if queue is None:
            raise unavailable()
        try:
            async with sessions() as db, db.begin():
                await db.execute(text("SET TRANSACTION READ ONLY"))
                item = await queue.find_pending(db, request_id)
                if item is not None and item.id == request_id:
                    return item
                raise ApiError(404, "verification_request_not_found", "Pending request not found.")
        except (OSError, SQLAlchemyError):
            logger.warning("Could not read manual verification request")
        raise unavailable()

    @router.patch("/verification-requests/{request_id}", responses=error_responses(409))
    async def decide(
        request_id: UUID, body: DecisionBody, actor: Admin, request: Request
    ) -> DecisionReceipt:
        if not body.confirmed:
            raise validation_error(
                [
                    FieldError(
                        field="confirmed",
                        code="confirmation_required",
                        message="Confirm the verification decision.",
                    )
                ]
            )
        token = bearer_token(request)
        try:
            claims = validate_access_token(token, tokens) if token else None
        except InvalidAccessToken:
            claims = None
        if claims is None or claims.user_id != actor.id:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        if queue is None:
            raise unavailable()
        async with sessions() as db:
            await ManualVerification(db, queue).resolve(actor, claims, request_id, body.decision)
        return DecisionReceipt(request_id=request_id, decision=body.decision)

    return router
