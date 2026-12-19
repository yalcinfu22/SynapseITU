from dataclasses import asdict, replace
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.admin.models import AdminAuditEvent
from app.admin.user_models import ManagedUser, UserQuery
from app.admin.user_repository import UserChangeConflict, UserWriteError
from app.admin.user_service import UserManagementService
from app.auth.current_user import CurrentUser
from app.errors import ApiError

NOW = datetime(2026, 12, 6, tzinfo=UTC)
ADMIN_ID = UUID(int=1)
ADMIN = CurrentUser(ADMIN_ID, "admin", verified=True)
OTHER_ADMIN = ManagedUser(UUID(int=2), "Second Admin", "second@example.test", "admin", True, False)
STUDENT = ManagedUser(UUID(int=3), "Ada Student", "ada@example.test", "student", True, False)
OWNER = ManagedUser(UUID(int=4), "Owner Ada", "owner@example.test", "owner", False, True)
OTHER_OWNER = ManagedUser(UUID(int=5), "Other Owner", "other@example.test", "owner", True, True)
ADMIN_ROW = ManagedUser(ADMIN_ID, "Team Admin", "admin@example.test", "admin", True, False)


class UserStore:
    """Sequential fake for the service contract. Concurrency belongs to adapter tests."""

    def __init__(self) -> None:
        users = (OTHER_OWNER, STUDENT, ADMIN_ROW, OWNER, OTHER_ADMIN)
        self.state = {user.id: user for user in users}, ()
        self.reads = 0
        self.writes = 0
        self.fail_audit = False

    async def list_users(self, query: UserQuery) -> tuple[ManagedUser, ...]:
        self.reads += 1
        users, _ = self.state
        return tuple(
            user
            for user in sorted(users.values(), key=lambda row: row.id)
            if (query.after is None or user.id > query.after)
            and (query.role is None or user.role == query.role)
            and (query.verified is None or user.verified == query.verified)
            and (query.suspended is None or user.suspended == query.suspended)
            and (
                not query.search
                or query.search.casefold() in user.name.casefold()
                or query.search.casefold() in user.email.casefold()
            )
        )[: query.limit]

    async def get_user(self, user_id: UUID) -> ManagedUser | None:
        self.reads += 1
        return self.state[0].get(user_id)

    async def update_with_audit(
        self, previous: ManagedUser, updated: ManagedUser, event: AdminAuditEvent
    ) -> ManagedUser:
        self.writes += 1
        users, events = self.state
        actor = users.get(event.admin_id)
        if actor is None or actor.role != "admin" or actor.suspended:
            raise UserChangeConflict("actor_inactive")
        if users.get(previous.id) != previous:
            raise UserChangeConflict("target_changed")
        staged = users | {previous.id: updated}
        if not any(user.role == "admin" and not user.suspended for user in staged.values()):
            raise UserChangeConflict("last_active_admin")
        if self.fail_audit:
            raise UserWriteError("private target ada@example.test")
        self.state = staged, (*events, event)
        return updated


@pytest.fixture
def store() -> UserStore:
    return UserStore()


@pytest.fixture
def service(store: UserStore) -> UserManagementService:
    return UserManagementService(store, clock=lambda: NOW)


async def test_lists_in_stable_order_with_bounded_cursor(service: UserManagementService) -> None:
    page = await service.list_users(ADMIN, UserQuery(limit=2))
    assert page == (ADMIN_ROW, OTHER_ADMIN)
    assert await service.list_users(ADMIN, UserQuery(limit=2, after=page[-1].id)) == (
        STUDENT,
        OWNER,
    )


async def test_search_and_combined_filters(service: UserManagementService) -> None:
    assert await service.list_users(ADMIN, UserQuery(search="  ADA  ")) == (STUDENT, OWNER)
    assert await service.list_users(ADMIN, UserQuery(search="OTHER@EXAMPLE")) == (OTHER_OWNER,)
    assert await service.list_users(
        ADMIN, UserQuery(search="example.test", role="owner", verified=False, suspended=True)
    ) == (OWNER,)
    assert await service.list_users(ADMIN, UserQuery(search="nobody")) == ()


async def test_projection_includes_only_admin_view_fields(service: UserManagementService) -> None:
    [user] = await service.list_users(ADMIN, UserQuery(role="student"))
    assert set(asdict(user)) == {"id", "name", "email", "role", "verified", "suspended"}
    assert user.email not in repr(user) and user.name not in repr(user)


@pytest.mark.parametrize(
    "query",
    [
        UserQuery(limit=0),
        UserQuery(limit=101),
        UserQuery(limit=True),
        UserQuery(search="x" * 255),
        UserQuery(search="invalid\x00text"),
    ],
)
async def test_invalid_list_query_does_not_reach_repository(
    service: UserManagementService, store: UserStore, query: UserQuery
) -> None:
    with pytest.raises(ApiError) as caught:
        await service.list_users(ADMIN, query)
    assert caught.value.status == 422
    assert store.reads == 0


@pytest.mark.parametrize(
    "actor",
    [
        CurrentUser(STUDENT.id, "student", True),
        CurrentUser(OWNER.id, "owner", True),
        replace(ADMIN, suspended=True),
    ],
)
async def test_denied_actors_have_no_side_effects(
    service: UserManagementService, store: UserStore, actor: CurrentUser
) -> None:
    with pytest.raises(ApiError) as read:
        await service.list_users(actor)
    for mutate in (
        lambda: service.change_role(actor, STUDENT.id, "owner", confirmed=True),
        lambda: service.suspend(actor, STUDENT.id, confirmed=True),
        lambda: service.reactivate(actor, OWNER.id, confirmed=True),
    ):
        with pytest.raises(ApiError) as write:
            await mutate()
        assert write.value.status == 403
    assert read.value.status == 403
    assert store.reads == store.writes == 0
    assert not store.state[1]


async def test_role_change_with_one_privacy_safe_audit(
    service: UserManagementService, store: UserStore
) -> None:
    changed = await service.change_role(ADMIN, STUDENT.id, "owner", confirmed=True)
    assert changed == replace(STUDENT, role="owner")
    assert store.state[0][STUDENT.id] == changed
    [event] = store.state[1]
    assert asdict(event) == {
        "admin_id": ADMIN_ID,
        "action": "user.role_changed",
        "target_type": "user",
        "target_ref": str(STUDENT.id),
        "occurred_at": NOW,
    }
    assert STUDENT.email not in repr(event)


async def test_suspension_and_reactivation_each_record_one_event(
    service: UserManagementService, store: UserStore
) -> None:
    assert await service.suspend(ADMIN, STUDENT.id, confirmed=True) == replace(
        STUDENT, suspended=True
    )
    assert await service.reactivate(ADMIN, STUDENT.id, confirmed=True) == STUDENT
    assert [event.action for event in store.state[1]] == ["user.suspended", "user.reactivated"]
    assert all(event.target_ref == str(STUDENT.id) for event in store.state[1])


async def test_confirmation_is_required_without_side_effects(
    service: UserManagementService, store: UserStore
) -> None:
    for mutate in (
        lambda: service.change_role(ADMIN, STUDENT.id, "owner", confirmed=False),
        lambda: service.suspend(ADMIN, STUDENT.id),
        lambda: service.reactivate(ADMIN, OWNER.id, confirmed=False),
        lambda: service.suspend(ADMIN, STUDENT.id, confirmed=1),
    ):
        with pytest.raises(ApiError) as caught:
            await mutate()
        assert caught.value.status == 422
    assert store.reads == store.writes == 0
    assert not store.state[1]


async def test_invalid_role_and_missing_and_unchanged_targets_are_safe(
    service: UserManagementService, store: UserStore
) -> None:
    private_input = "do-not-echo@example.test"
    with pytest.raises(ApiError) as invalid:
        await service.change_role(ADMIN, STUDENT.id, private_input, confirmed=True)
    assert invalid.value.status == 422
    assert private_input not in repr(invalid.value.fields)

    with pytest.raises(ApiError) as absent:
        await service.suspend(ADMIN, UUID(int=99), confirmed=True)
    assert absent.value.status == 404
    for mutate in (
        lambda: service.change_role(ADMIN, STUDENT.id, "student", confirmed=True),
        lambda: service.suspend(ADMIN, OWNER.id, confirmed=True),
        lambda: service.reactivate(ADMIN, STUDENT.id, confirmed=True),
    ):
        with pytest.raises(ApiError) as no_change:
            await mutate()
        assert no_change.value.status == 409
    assert store.writes == 0
    assert not store.state[1]


async def test_self_demotion_self_suspension_and_promotion_are_blocked(
    service: UserManagementService, store: UserStore
) -> None:
    for mutate in (
        lambda: service.change_role(ADMIN, ADMIN_ID, "student", confirmed=True),
        lambda: service.suspend(ADMIN, ADMIN_ID, confirmed=True),
        lambda: service.change_role(ADMIN, STUDENT.id, "admin", confirmed=True),
    ):
        with pytest.raises(ApiError) as caught:
            await mutate()
        assert caught.value.status == 409
    assert store.reads == store.writes == 0
    assert not store.state[1]


async def test_active_admin_can_suspend_other_admin_but_stale_actor_cannot_write(
    service: UserManagementService, store: UserStore
) -> None:
    changed = await service.suspend(ADMIN, OTHER_ADMIN.id, confirmed=True)
    assert changed.suspended
    prior = store.state
    stale_actor = CurrentUser(OTHER_ADMIN.id, "admin", verified=True)
    with pytest.raises(ApiError) as caught:
        await service.suspend(stale_actor, ADMIN_ID, confirmed=True)
    assert caught.value.status == 403
    assert store.state == prior


@pytest.mark.parametrize(
    ("reason", "status", "code"),
    [
        ("target_changed", 409, "user_state_changed"),
        ("last_active_admin", 409, "last_active_admin"),
    ],
)
async def test_repository_conflict_preserves_state(
    service: UserManagementService,
    store: UserStore,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    status: int,
    code: str,
) -> None:
    async def conflict(*args):
        raise UserChangeConflict(reason)

    monkeypatch.setattr(store, "update_with_audit", conflict)
    prior = store.state
    with pytest.raises(ApiError) as caught:
        await service.change_role(ADMIN, OTHER_ADMIN.id, "owner", confirmed=True)
    assert (caught.value.status, caught.value.code) == (status, code)
    assert store.state == prior


async def test_audit_failure_rolls_back_user_update_and_hides_repository_details(
    service: UserManagementService, store: UserStore
) -> None:
    prior = store.state
    store.fail_audit = True
    with pytest.raises(ApiError) as caught:
        await service.change_role(ADMIN, STUDENT.id, "owner", confirmed=True)
    assert caught.value.status == 503
    assert caught.value.__context__ is None
    assert STUDENT.email not in str(caught.value)
    assert store.state == prior
