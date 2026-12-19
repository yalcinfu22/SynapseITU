from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.admin.models import SettingsAuditEvent, SettingValue
from app.admin.repository import SettingsWriteError
from app.admin.service import AdminSettingsService, SettingsReader
from app.auth.current_user import CurrentUser
from app.errors import ApiError

ACTOR_ID = UUID("00000000-0000-4000-8000-000000000083")
ADMIN = CurrentUser(ACTOR_ID, "admin", verified=True)
NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
DEFAULTS = {
    "monthly_limit": 10,
    "answer_upvote_reward": 2,
    "accepted_answer_reward": 5,
    "profile_completion_reward": 10,
    "verified_user_post_reward": 1,
    "minimum_question_boost": 5,
    "extra_cv_adaptor_run_cost": 10,
}
FEATURES = (
    "ai_search",
    "cv_adaptor",
    "cv_summary",
    "discovery",
    "candidate_ranking",
    "chatbot",
    "knowledge_search",
)


class SettingsStore:
    def __init__(self) -> None:
        self.state: tuple[dict[str, SettingValue], tuple[SettingsAuditEvent, ...]] = ({}, ())
        self.reads = 0
        self.writes = 0
        self.fail_audit = False

    async def read_settings(self, keys: Sequence[str]) -> dict[str, SettingValue]:
        self.reads += 1
        return {key: self.state[0][key] for key in keys if key in self.state[0]}

    async def set_with_audit(self, value: SettingValue, audit: SettingsAuditEvent) -> None:
        self.writes += 1
        settings, events = self.state
        staged = settings | {audit.target_ref: value}
        if self.fail_audit:
            raise SettingsWriteError("synthetic private database detail")
        self.state = staged, (*events, audit)


@pytest.fixture
def store() -> SettingsStore:
    return SettingsStore()


@pytest.fixture
def service(store: SettingsStore) -> AdminSettingsService:
    return AdminSettingsService(store, clock=lambda: NOW)


async def test_initial_settings_match_n09(
    service: AdminSettingsService, store: SettingsStore
) -> None:
    settings = await service.get_settings(ADMIN)
    assert settings == DEFAULTS | dict.fromkeys((f"ai_feature.{name}" for name in FEATURES), False)
    assert store.state == ({}, ())


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("monthly_limit", 0),
        ("answer_upvote_reward", 0),
        ("accepted_answer_reward", 7),
        ("profile_completion_reward", 13),
        ("verified_user_post_reward", 3),
        ("minimum_question_boost", 1),
        ("extra_cv_adaptor_run_cost", 0),
        ("ai_feature.ai_search", True),
    ],
)
async def test_success_updates_settings_with_one_audit_entry(
    service: AdminSettingsService, store: SettingsStore, key: str, value: SettingValue
) -> None:
    await service.set_setting(ADMIN, key, value)

    assert (await service.get_settings(ADMIN))[key] == value
    assert store.writes == 1
    settings, events = store.state
    assert settings == {key: value}
    [event] = events
    assert asdict(event) == {
        "admin_id": ACTOR_ID,
        "action": "settings.update",
        "target_type": "app_setting",
        "target_ref": key,
        "occurred_at": NOW,
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("monthly_limit", -1),
        ("monthly_limit", "10"),
        ("monthly_limit", True),
        ("monthly_limit", 10.0),
        ("answer_upvote_reward", 2.5),
        ("answer_upvote_reward", None),
        ("extra_cv_adaptor_run_cost", {}),
        ("minimum_question_boost", 0),
        ("ai_feature.ai_search", 1),
        ("ai_feature.ai_search", "false"),
        ("ai_feature.unknown", True),
        ("private@example.test", 1),
    ],
)
async def test_invalid_setting_never_reaches_storage(
    service: AdminSettingsService, store: SettingsStore, key: str, value: object
) -> None:
    with pytest.raises(ApiError) as caught:
        await service.set_setting(ADMIN, key, value)

    assert caught.value.status == 422
    assert caught.value.code == "validation_failed"
    assert "private@example.test" not in repr(caught.value.fields)
    assert store.reads == store.writes == 0
    assert store.state == ({}, ())


@pytest.mark.parametrize(
    "actor",
    [
        CurrentUser(ACTOR_ID, "student", verified=True),
        CurrentUser(ACTOR_ID, "owner", verified=True),
        CurrentUser(ACTOR_ID, "admin", verified=True, suspended=True),
    ],
)
async def test_unauthorized_actors_cannot_read_or_change_settings(
    service: AdminSettingsService, store: SettingsStore, actor: CurrentUser
) -> None:
    with pytest.raises(ApiError) as denied_read:
        await service.get_settings(actor)
    with pytest.raises(ApiError) as denied_write:
        await service.set_setting(actor, "monthly_limit", 0)

    assert denied_read.value.status == denied_write.value.status == 403
    assert store.reads == store.writes == 0
    assert store.state == ({}, ())


@pytest.mark.parametrize("feature", FEATURES)
async def test_each_feature_switch_is_independent_and_read_fresh(
    service: AdminSettingsService, store: SettingsStore, feature: str
) -> None:
    reader = SettingsReader(store)
    assert not await reader.is_on(feature)
    await service.set_setting(ADMIN, f"ai_feature.{feature}", True)
    assert await reader.is_on(feature)
    for other in FEATURES:
        if other != feature:
            assert not await reader.is_on(other)
    await service.set_setting(ADMIN, f"ai_feature.{feature}", False)
    assert not await reader.is_on(feature)


async def test_switch_reader_fails_closed_for_unknown_and_invalid_flags(
    store: SettingsStore,
) -> None:
    store.state = ({"ai_feature.unknown": True, "ai_feature.ai_search": 1}, ())
    reader = SettingsReader(store)
    assert not await reader.is_on("unknown")
    assert store.reads == 0
    assert not await reader.is_on("ai_search")


async def test_credit_consumer_reads_current_policy_without_write_access(
    service: AdminSettingsService, store: SettingsStore
) -> None:
    reader = SettingsReader(store)
    assert asdict(await reader.credit_parameters()) == DEFAULTS | {"cv_adaptor_enabled": False}
    await service.set_setting(ADMIN, "monthly_limit", 0)
    await service.set_setting(ADMIN, "extra_cv_adaptor_run_cost", 6)
    await service.set_setting(ADMIN, "ai_feature.cv_adaptor", True)
    policy = await reader.credit_parameters()
    # Fields used by Amr's AllowancePolicy on the proposed allowance branch.
    assert (policy.monthly_limit, policy.extra_cv_adaptor_run_cost, policy.cv_adaptor_enabled) == (
        0,
        6,
        True,
    )
    assert not hasattr(reader, "set_setting")


async def test_bad_stored_number_does_not_fall_back_to_allowance(store: SettingsStore) -> None:
    store.state = ({"monthly_limit": True}, ())
    with pytest.raises(ApiError) as caught:
        await SettingsReader(store).credit_parameters()
    assert caught.value.status == 503


async def test_audit_failure_leaves_existing_state_unchanged(
    service: AdminSettingsService, store: SettingsStore
) -> None:
    await service.set_setting(ADMIN, "monthly_limit", 8)
    prior = store.state
    store.fail_audit = True
    with pytest.raises(ApiError) as caught:
        await service.set_setting(ADMIN, "monthly_limit", 12)

    assert caught.value.status == 503
    assert caught.value.__context__ is None
    assert "synthetic private database detail" not in str(caught.value)
    assert store.state == prior


@pytest.mark.parametrize("key", DEFAULTS)
async def test_credit_ceiling_on_write_and_both_read_paths(service, store, key):
    limit = 2_147_483_647
    reader = SettingsReader(store)
    await service.set_setting(ADMIN, key, limit)
    assert (
        (await service.get_settings(ADMIN))[key]
        == getattr(await reader.credit_parameters(), key)
        == limit
    )
    prior = store.state
    with pytest.raises(ApiError) as invalid:
        await service.set_setting(ADMIN, key, limit + 1)
    assert invalid.value.status == 422 and store.state == prior
    store.state = ({key: limit + 1}, ())
    with pytest.raises(ApiError) as admin_read:
        await service.get_settings(ADMIN)
    with pytest.raises(ApiError) as consumer_read:
        await reader.credit_parameters()
    assert admin_read.value.status == consumer_read.value.status == 503
