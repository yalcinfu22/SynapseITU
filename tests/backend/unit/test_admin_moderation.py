import asyncio
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.admin.models import AdminAuditEvent
from app.admin.moderation import ModerationService
from app.admin.moderation_models import (
    ModerationHistoryEntry,
    ModerationNotice,
    PostContext,
    ReportCursor,
    ReportDetails,
    ReportQueueItem,
    ReportState,
    ReportStatus,
    ReportTarget,
)
from app.admin.moderation_repository import (
    ModerationWriteError,
    PlanResolution,
)
from app.admin.user_repository import UserChangeConflict
from app.auth.current_user import CurrentUser
from app.errors import ApiError

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)
ADMIN = CurrentUser(UUID(int=1), "admin", verified=True)
AUTHOR = CurrentUser(UUID(int=2), "student", verified=True)
POST = UUID(int=3)
POST_REPORT = UUID(int=5)
USER_REPORT = UUID(int=4)
REASON = "Private report explanation"
BODY = "Private post context"


class ReportStore:
    """Serial fake with a single commit point. This does not exercise database locks."""

    def __init__(self) -> None:
        self.reports = {
            POST_REPORT: ReportDetails(
                report=ReportQueueItem(POST_REPORT, NOW - timedelta(days=1), POST, None),
                status="open",
                reason=REASON,
                subject_id=AUTHOR.id,
                post=PostContext(POST, UUID(int=6), UUID(int=7), "Thread title", BODY, "visible"),
                author_history=(ModerationHistoryEntry("moderation.warn", USER_REPORT, NOW),),
            ),
            USER_REPORT: ReportDetails(
                report=ReportQueueItem(USER_REPORT, NOW - timedelta(days=1), None, AUTHOR.id),
                status="open",
                reason="Synthetic account report",
                subject_id=AUTHOR.id,
            ),
        }
        self.users = {ADMIN.id: ADMIN, AUTHOR.id: AUTHOR}
        self.audit: tuple[AdminAuditEvent, ...] = ()
        self.outbox: tuple[ModerationNotice, ...] = ()
        self.fail_at = ""
        self.calls = 0
        self.lock = asyncio.Lock()

    async def list_reports(
        self,
        limit: int,
        after: ReportCursor | None,
        status: ReportStatus,
        target: ReportTarget | None,
    ) -> tuple[ReportQueueItem, ...]:
        self.calls += 1
        return tuple(
            sorted(
                (
                    d.report
                    for d in self.reports.values()
                    if d.status == status
                    and (target is None or (target == "post") == (d.report.post_id is not None))
                    and (
                        after is None
                        or (d.report.created_at, d.report.id) > (after.created_at, after.id)
                    )
                ),
                key=lambda r: (r.created_at, r.id),
            )
        )[:limit]

    async def read_details(self, report_id: UUID) -> ReportDetails | None:
        self.calls += 1
        return self.reports.get(report_id)

    async def resolve(self, admin_id: UUID, report_id: UUID, plan: PlanResolution) -> None:
        self.calls += 1
        async with self.lock:
            actor = self.users.get(admin_id)
            if actor is None or actor.suspended or actor.role != "admin":
                raise UserChangeConflict("actor_inactive")
            detail = self.reports.get(report_id)
            state = None
            subject = None
            if detail is not None:
                subject = self.users.get(detail.subject_id)
                state = ReportState(
                    detail.status,
                    detail.report.post_id,
                    detail.post.visibility if detail.post else None,
                    subject.id if subject else None,
                    subject.suspended if subject else False,
                )
            change = plan(state)
            assert detail is not None
            post = detail.post
            if change.post_visibility is not None:
                assert post is not None
                post = replace(post, visibility=change.post_visibility)
            users = self.users.copy()
            if change.suspend_user_id is not None:
                assert subject and subject.id == change.suspend_user_id
                users[subject.id] = replace(subject, suspended=True)
                if not any(u.role == "admin" and not u.suspended for u in users.values()):
                    raise UserChangeConflict("last_active_admin")
            self._check_failure("action")
            reports = self.reports | {
                report_id: replace(
                    detail, post=post, status=change.status, resolved_at=change.audit.occurred_at
                )
            }
            audit = (*self.audit, change.audit)
            self._check_failure("audit")
            outbox = self.outbox
            if change.notice is not None:
                outbox = (*outbox, change.notice)
                self._check_failure("outbox")
            self.reports, self.users, self.audit, self.outbox = reports, users, audit, outbox

    def _check_failure(self, stage: str) -> None:
        if self.fail_at == stage:
            raise ModerationWriteError(REASON)


@pytest.fixture
def store() -> ReportStore:
    return ReportStore()


@pytest.fixture
def service(store: ReportStore) -> ModerationService:
    return ModerationService(store, clock=lambda: NOW)


async def test_open_queue_and_detail_are_bounded_and_privacy_safe(
    store: ReportStore, service: ModerationService
) -> None:
    page = await service.list_reports(ADMIN, limit=1)
    [item] = page
    assert item.id == USER_REPORT
    next_page = await service.list_reports(ADMIN, after=ReportCursor(item.created_at, item.id))
    assert [item.id for item in next_page] == [POST_REPORT]
    assert await service.list_reports(ADMIN, after=ReportCursor(NOW, POST_REPORT)) == ()
    detail = await service.get_report(ADMIN, POST_REPORT)
    assert detail.reason == REASON
    assert detail.post and detail.post.body == BODY and detail.post.thread_id == UUID(int=7)
    assert detail.subject_id == AUTHOR.id
    assert detail.author_history == (ModerationHistoryEntry("moderation.warn", USER_REPORT, NOW),)
    assert set(asdict(detail)) == {
        "report",
        "status",
        "reason",
        "subject_id",
        "post",
        "author_history",
        "resolved_at",
    }
    assert REASON not in repr(detail) and BODY not in repr(detail)
    assert "reason" not in asdict(item) and "reporter_id" not in asdict(item)
    assert not store.audit and not store.outbox


@pytest.mark.parametrize(
    "actor", [AUTHOR, replace(AUTHOR, role="owner"), replace(ADMIN, suspended=True)]
)
async def test_non_admins_cannot_read_or_resolve(
    store: ReportStore, service: ModerationService, actor: CurrentUser
) -> None:
    for operation in (
        lambda: service.list_reports(actor),
        lambda: service.get_report(actor, POST_REPORT),
        lambda: service.resolve_report(actor, POST_REPORT, "hide"),
    ):
        with pytest.raises(ApiError) as caught:
            await operation()
        assert caught.value.status == 403
    assert store.calls == 0
    assert not store.audit and not store.outbox


@pytest.mark.parametrize(
    ("report_id", "action", "status", "visibility", "suspended", "notice"),
    [
        (POST_REPORT, "hide", "resolved", "hidden", False, "post_hidden"),
        (POST_REPORT, "remove", "resolved", "removed", False, None),
        (POST_REPORT, "warn", "resolved", "visible", False, "user_warned"),
        (USER_REPORT, "warn", "resolved", None, False, "user_warned"),
        (POST_REPORT, "suspend", "resolved", "visible", True, None),
        (USER_REPORT, "suspend", "resolved", None, True, None),
        (POST_REPORT, "dismiss", "dismissed", "visible", False, None),
        (USER_REPORT, "dismiss", "dismissed", None, False, None),
    ],
)
async def test_resolution_applies_action_and_one_audit(
    store: ReportStore,
    service: ModerationService,
    report_id: UUID,
    action: str,
    status: str,
    visibility: str | None,
    suspended: bool,
    notice: str | None,
) -> None:
    result = await service.resolve_report(ADMIN, report_id, action)
    detail = store.reports[report_id]
    assert (result.report_id, result.status, result.resolved_at) == (report_id, status, NOW)
    assert (detail.status, detail.resolved_at) == (status, NOW)
    assert (detail.post.visibility if detail.post else None) == visibility
    assert store.users[AUTHOR.id].suspended is suspended
    [audit] = store.audit
    assert asdict(audit) == {
        "admin_id": ADMIN.id,
        "target_ref": str(report_id),
        "occurred_at": NOW,
        "action": f"moderation.{action}",
        "target_type": "report",
    }
    if notice is None:
        assert store.outbox == ()
    else:
        [intent] = store.outbox
        assert intent.event_key == f"moderation:{report_id}"
        assert intent.topic == "moderation.outcome"
        assert asdict(intent) == {
            "report_id": report_id,
            "recipient_id": AUTHOR.id,
            "outcome": notice,
        }
    assert report_id not in {r.id for r in await service.list_reports(ADMIN)}


async def test_dismissal_keeps_an_already_hidden_post_hidden(
    store: ReportStore, service: ModerationService
) -> None:
    detail = store.reports[POST_REPORT]
    store.reports[POST_REPORT] = replace(detail, post=replace(detail.post, visibility="hidden"))
    await service.resolve_report(ADMIN, POST_REPORT, "dismiss")
    assert store.reports[POST_REPORT].post.visibility == "hidden"


async def test_missing_targets_fail_safely_and_can_be_dismissed(
    store: ReportStore, service: ModerationService
) -> None:
    detail = store.reports[POST_REPORT]
    store.reports[POST_REPORT] = replace(detail, post=None, subject_id=None)
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, POST_REPORT, "hide")
    assert caught.value.status == 409 and REASON not in str(caught.value)
    assert not store.audit and not store.outbox
    await service.resolve_report(ADMIN, POST_REPORT, "dismiss")
    assert store.reports[POST_REPORT].status == "dismissed"


async def test_post_may_be_hidden_without_a_deleted_author_to_notify(
    store: ReportStore, service: ModerationService
) -> None:
    del store.users[AUTHOR.id]
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, POST_REPORT, "warn")
    assert caught.value.status == 409
    assert not store.audit and not store.outbox
    await service.resolve_report(ADMIN, POST_REPORT, "hide")
    assert store.reports[POST_REPORT].post.visibility == "hidden"
    assert len(store.audit) == 1 and not store.outbox


async def test_invalid_actions_and_missing_report_make_no_changes(
    store: ReportStore, service: ModerationService
) -> None:
    for report_id, action, status in (
        (POST_REPORT, REASON, 422),
        (USER_REPORT, "hide", 409),
        (USER_REPORT, "remove", 409),
        (UUID(int=999), "dismiss", 404),
    ):
        with pytest.raises(ApiError) as caught:
            await service.resolve_report(ADMIN, report_id, action)
        assert caught.value.status == status
        assert REASON not in str(caught.value) and REASON not in repr(caught.value.fields)
    with pytest.raises(ApiError) as caught:
        await service.get_report(ADMIN, UUID(int=999))
    assert caught.value.status == 404
    assert not store.audit and not store.outbox


@pytest.mark.parametrize("second_action", ["hide", "dismiss"])
async def test_competing_resolutions_only_commit_once(
    store: ReportStore, service: ModerationService, second_action: str
) -> None:
    outcomes = await asyncio.gather(
        service.resolve_report(ADMIN, POST_REPORT, "hide"),
        service.resolve_report(ADMIN, POST_REPORT, second_action),
        return_exceptions=True,
    )
    errors = [error for error in outcomes if isinstance(error, ApiError)]
    assert [error.code for error in errors] == ["report_closed"]
    assert len(store.audit) == len(store.outbox) == 1


async def test_self_suspension_and_stale_admin_are_rejected(
    store: ReportStore, service: ModerationService
) -> None:
    store.reports[USER_REPORT] = replace(store.reports[USER_REPORT], subject_id=ADMIN.id)
    with pytest.raises(ApiError) as self_error:
        await service.resolve_report(ADMIN, USER_REPORT, "suspend")
    assert self_error.value.code == "admin_self_change"
    store.users[ADMIN.id] = replace(ADMIN, role="owner")
    with pytest.raises(ApiError) as stale:
        await service.resolve_report(ADMIN, POST_REPORT, "hide")
    assert stale.value.status == 403
    assert not store.audit and not store.outbox


@pytest.mark.parametrize("stage", ["action", "audit", "outbox"])
async def test_transaction_failure_leaves_all_records_unchanged(
    store: ReportStore, service: ModerationService, stage: str
) -> None:
    before = (store.reports, store.users, store.audit, store.outbox)
    store.fail_at = stage
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, POST_REPORT, "hide")
    assert caught.value.status == 503 and caught.value.__context__ is None
    assert REASON not in str(caught.value)
    assert (store.reports, store.users, store.audit, store.outbox) == before


@pytest.mark.parametrize(("visibility", "action"), [("hidden", "hide"), ("removed", "remove")])
async def test_invalid_visibility_transitions_leave_the_report_open(
    store: ReportStore, service: ModerationService, visibility: str, action: str
) -> None:
    detail = store.reports[POST_REPORT]
    assert detail.post is not None
    store.reports[POST_REPORT] = replace(detail, post=replace(detail.post, visibility=visibility))
    before = store.reports.copy()
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, POST_REPORT, action)
    assert caught.value.code == "invalid_post_visibility"
    assert store.reports == before and not store.audit and not store.outbox


async def test_audit_failure_does_not_suspend_the_subject(
    store: ReportStore, service: ModerationService
) -> None:
    store.fail_at = "audit"
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, USER_REPORT, "suspend")
    assert caught.value.status == 503
    assert not store.users[AUTHOR.id].suspended
    assert store.reports[USER_REPORT].status == "open"
    assert not store.audit and not store.outbox


async def test_admin_suspension_respects_the_transactional_lockout_guard(
    store: ReportStore, service: ModerationService, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = replace(ADMIN, id=AUTHOR.id)
    store.users[other.id] = other

    async def reject_lockout(admin_id: UUID, report_id: UUID, plan: PlanResolution) -> None:
        change = plan(ReportState("open", None, None, other.id, False))
        assert change.suspend_user_id == other.id
        raise UserChangeConflict("last_active_admin")

    monkeypatch.setattr(store, "resolve", reject_lockout)
    with pytest.raises(ApiError) as caught:
        await service.resolve_report(ADMIN, USER_REPORT, "suspend")
    assert caught.value.code == "last_active_admin"
    assert store.users[other.id] == other
    assert store.reports[USER_REPORT].status == "open"
    assert not store.audit and not store.outbox
