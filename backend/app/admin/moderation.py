"""Resolve reports with the shared administrator and audit contracts."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from app.admin.authorization import forbid_admin_self_change, require_admin
from app.admin.models import AdminAuditEvent
from app.admin.moderation_models import (
    ModerationNotice,
    ModerationResult,
    ReportCursor,
    ReportDetails,
    ReportQueueItem,
    ReportState,
    ReportStatus,
    ReportTarget,
    ResolutionPlan,
)
from app.admin.moderation_repository import ModerationRepository, ModerationWriteError
from app.admin.user_repository import UserChangeConflict
from app.auth.current_user import CurrentUser
from app.errors import ApiError, FieldError, validation_error

MAX_REPORT_PAGE_SIZE = 100
_ACTIONS = ("hide", "remove", "warn", "suspend", "dismiss")


class ModerationService:
    def __init__(
        self,
        repository: ModerationRepository,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._clock = clock

    async def list_reports(
        self,
        actor: CurrentUser,
        *,
        limit: int = 50,
        after: ReportCursor | None = None,
        status: ReportStatus = "open",
        target: ReportTarget | None = None,
    ) -> tuple[ReportQueueItem, ...]:
        require_admin(actor)
        if type(limit) is not int or not 1 <= limit <= MAX_REPORT_PAGE_SIZE:
            raise _invalid("limit", f"Enter a page size from 1 to {MAX_REPORT_PAGE_SIZE}.")
        if after is not None and after.created_at.utcoffset() is None:
            raise _invalid("after", "Enter a time zone-aware report cursor.")
        return await self._repository.list_reports(limit, after, status, target)

    async def get_report(self, actor: CurrentUser, report_id: UUID) -> ReportDetails:
        require_admin(actor)
        detail = await self._repository.read_details(report_id)
        if detail is None:
            raise _report_not_found()
        return detail

    async def resolve_report(
        self, actor: CurrentUser, report_id: UUID, action: str
    ) -> ModerationResult:
        require_admin(actor)
        if action not in _ACTIONS:
            raise _invalid("action", "Choose a known moderation action.")
        now = self._clock()
        result = ModerationResult(
            report_id, "dismissed" if action == "dismiss" else "resolved", now
        )
        audit = AdminAuditEvent(
            admin_id=actor.id,
            target_ref=str(report_id),
            occurred_at=now,
            action=f"moderation.{action}",
            target_type="report",
        )

        def plan(state: ReportState | None) -> ResolutionPlan:
            return _plan_resolution(result, audit, action, state)

        try:
            await self._repository.resolve(actor.id, report_id, plan)
        except UserChangeConflict as conflict:
            if conflict.reason == "actor_inactive":
                error = ApiError(403, "forbidden", "Administrator access is required.")
            elif conflict.reason == "last_active_admin":
                error = ApiError(
                    409, "last_active_admin", "At least one active administrator is required."
                )
            else:
                error = ApiError(
                    409, "report_target_changed", "The report target changed. Reload and try again."
                )
        except ModerationWriteError:
            error = ApiError(
                503, "moderation_unavailable", "Could not resolve the report. Try again later."
            )
        else:
            return result
        raise error


def _plan_resolution(
    result: ModerationResult, audit: AdminAuditEvent, action: str, state: ReportState | None
) -> ResolutionPlan:
    if state is None:
        raise _report_not_found()
    if state.status != "open":
        raise ApiError(409, "report_closed", "This report has already been closed.")
    if action == "dismiss":
        return ResolutionPlan(result.status, audit)
    if state.post_id is not None and state.post_visibility is None:
        raise _target_unavailable()
    if action in ("hide", "remove"):
        if state.post_id is None:
            raise ApiError(409, "post_report_required", "This action requires a reported post.")
        if action == "hide":
            if state.post_visibility != "visible":
                raise ApiError(409, "invalid_post_visibility", "Only a visible post can be hidden.")
            notice = (
                ModerationNotice(result.report_id, state.subject_id, "post_hidden")
                if state.subject_id is not None
                else None
            )
            return ResolutionPlan(result.status, audit, post_visibility="hidden", notice=notice)
        if state.post_visibility == "removed":
            raise ApiError(409, "invalid_post_visibility", "This post is already removed.")
        return ResolutionPlan(result.status, audit, post_visibility="removed")
    if state.subject_id is None:
        raise _target_unavailable()
    if action == "warn":
        notice = ModerationNotice(result.report_id, state.subject_id, "user_warned")
        return ResolutionPlan(result.status, audit, notice=notice)

    forbid_admin_self_change(audit.admin_id, state.subject_id)
    if state.subject_suspended:
        raise ApiError(409, "suspension_unchanged", "The reported account is already suspended.")
    return ResolutionPlan(result.status, audit, suspend_user_id=state.subject_id)


def _report_not_found() -> ApiError:
    return ApiError(404, "report_not_found", "Report not found.")


def _target_unavailable() -> ApiError:
    return ApiError(409, "report_target_unavailable", "The report target is unavailable.")


def _invalid(field: str, message: str) -> ApiError:
    return validation_error(
        [FieldError(field=field, code="invalid_moderation_input", message=message)]
    )
