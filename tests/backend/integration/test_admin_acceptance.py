"""FR-14/FR-16 acceptance against migrated PostgreSQL and the mounted admin API."""

from contextlib import asynccontextmanager
from secrets import token_bytes
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from postgres import alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import make_url
from test_admin_runtime import ORIGIN, account, login
from test_profile_runtime_integration import QUALIFYING_PROFILE

from app.admin.service import SettingsReader
from app.auth.browser import CookieTransport
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.credits.cv_runs import CVRunCredits, PaidRunConfirmationRequired
from app.credits.profile_runtime import SettingsSnapshots, bind_profile_reward
from app.credits.service import PostgresCredits
from app.db import async_database_url, create_engine, session_factory
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres
SETTINGS = "/admin/settings"
ALLOWANCE = "/credits/ai-allowance"


@pytest.fixture
def database(monkeypatch):
    monkeypatch.delenv("AI_SEARCH_KEEP_WARM_SECONDS", raising=False)
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        yield name
    finally:
        drop_database(name)


@asynccontextmanager
async def running_api(database, **options):
    app = create_app(
        database_url=url(database),
        auth=AuthSettings(
            AccessTokenConfig(token_bytes(32), "acceptance", "acceptance"), CookieTransport(ORIGIN)
        ),
        **options,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as api,
    ):
        yield app, api


def expect_json(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


async def update_settings(api, admin, values):
    for key, value in values.items():
        saved = expect_json(
            await api.patch(f"{SETTINGS}/{key}", headers=admin, json={"value": value})
        )
        assert saved == {"key": key, "value": value}


async def balance(api, actor):
    return expect_json(await api.get(ALLOWANCE, headers=actor))["credit_balance"]


async def question(api, actor):
    board = expect_json(await api.get("/boards/general"))["id"]
    response = await api.post(
        f"/boards/{board}/threads",
        headers=actor,
        json={"kind": "question", "title": "Acceptance question", "body": "A synthetic question"},
    )
    return expect_json(response, 201)["id"]


async def test_board_rewards_and_boost_minimum_follow_live_admin_updates(database):
    _, admin_email = account(database, "admin")
    _, asker_email = account(database, "student")
    _, answerer_email = account(database, "student")
    async with running_api(database) as (_, api):
        admin = await login(api, admin_email)
        asker = await login(api, asker_email)
        answerer = await login(api, answerer_email)
        previous_hold = None
        for post_reward, upvote, acceptance, minimum in ((6, 3, 8, 5), (11, 4, 9, 7)):
            await update_settings(
                api,
                admin,
                {
                    "verified_user_post_reward": post_reward,
                    "answer_upvote_reward": upvote,
                    "accepted_answer_reward": acceptance,
                    "minimum_question_boost": minimum,
                },
            )
            if previous_hold is not None:
                # Raising the minimum leaves the original hold and its retry valid.
                old_path, old_request, old_status = previous_hold
                assert (
                    expect_json(await api.get(old_path, headers=asker))["minimum_boost"] == minimum
                )
                replay = expect_json(
                    await api.post(f"{old_path}/boost", headers=asker, json=old_request)
                )
                assert replay == {**old_status, "minimum_boost": minimum}
                refund = expect_json(await api.post(f"{old_path}/close", headers=asker))
                assert refund["held_credits"] == 0
                assert refund["balance"] == old_status["balance"] + old_status["held_credits"]

            asker_before = await balance(api, asker)
            answerer_before = await balance(api, answerer)
            thread = await question(api, asker)
            assert await balance(api, asker) == asker_before + post_reward
            answer = expect_json(
                await api.post(
                    f"/posts/{thread}/replies", headers=answerer, json={"body": "Answer"}
                ),
                201,
            )["id"]
            assert await balance(api, answerer) == answerer_before + post_reward
            expect_json(await api.post(f"/posts/{answer}/votes", headers=asker, json={"value": 1}))
            assert await balance(api, answerer) == answerer_before + post_reward + upvote
            expect_json(
                await api.post(
                    f"/posts/{thread}/accepted-answer", headers=asker, json={"answer_id": answer}
                )
            )
            assert (
                await balance(api, answerer) == answerer_before + post_reward + upvote + acceptance
            )

            boost_question = await question(api, asker)
            held_path = f"/credits/questions/{boost_question}"
            before = expect_json(await api.get(held_path, headers=asker))
            assert before["minimum_boost"] == minimum
            rejected = await api.post(
                f"{held_path}/boost",
                headers=asker,
                json={"request_id": str(uuid4()), "amount": minimum - 1},
            )
            assert expect_json(rejected, 409)["error"]["code"] == "boost_rejected"
            assert expect_json(await api.get(held_path, headers=asker)) == before
            hold = {"request_id": str(uuid4()), "amount": minimum}
            accepted = expect_json(await api.post(f"{held_path}/boost", headers=asker, json=hold))
            assert accepted["held_credits"] == minimum
            assert accepted["balance"] == before["balance"] - minimum
            previous_hold = held_path, hold, accepted


async def test_profile_rewards_read_updated_amount_on_the_existing_runtime(database, tmp_path):
    _, admin_email = account(database, "admin")
    first, first_email = account(database, "student")
    second, second_email = account(database, "student")
    storage_id = uuid4()
    storage_root = tmp_path / "private-cvs"
    storage_root.mkdir(mode=0o700)
    (storage_root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")
    profile_config = ProfileRuntimeConfig(
        database_url=make_url(async_database_url(url(database))),
        storage_root=storage_root,
        storage_id=storage_id,
        consent_policy=CvConsentPolicy(revision="acceptance-v1", external_services=()),
    )
    async with running_api(
        database,
        profile_config=profile_config,
        profile_reward_factory=bind_profile_reward,
        run_profile_workers=False,
    ) as (_, api):
        admin = await login(api, admin_email)
        first_actor = await login(api, first_email)
        second_actor = await login(api, second_email)
        for amount, actor in ((12, first_actor), (19, second_actor)):
            await update_settings(api, admin, {"profile_completion_reward": amount})
            result = expect_json(
                await api.patch("/profiles/me", headers=actor, json=QUALIFYING_PROFILE)
            )
            assert result["completeness"]["qualifies_for_reward"]
            assert await balance(api, actor) == amount
        assert await balance(api, first_actor) == 12

    assert {
        (row["user_id"], row["amount"])
        for row in query(
            database,
            "SELECT a.user_id, r.amount FROM credit_reward_events r "
            "JOIN credit_accounts a ON a.key=r.account_key WHERE r.kind='profile'",
        )
    } == {(first, 12), (second, 19)}


async def test_committed_allowance_and_paid_holds_keep_their_terms_after_admin_changes(database):
    _, admin_email = account(database, "admin")
    student_id, student_email = account(database, "student")
    engine = create_engine(url(database))
    try:
        reader = SettingsReader(SettingsSnapshots(session_factory(engine)))
        async with asyncpg.create_pool(url(database), min_size=1, max_size=2) as pool:
            runs = CVRunCredits(PostgresCredits(pool, reader))
            async with running_api(database) as (app, api):
                admin = await login(api, admin_email)
                student = await login(api, student_email)
                await update_settings(
                    api,
                    admin,
                    {
                        "monthly_limit": 2,
                        "extra_cv_adaptor_run_cost": 8,
                        "ai_feature.cv_adaptor": True,
                        "verified_user_post_reward": 30,
                    },
                )
                await question(api, student)
                allowance = app.state.ai_search_service.allowance
                first = await allowance.reserve(str(student_id), "ai_search", "settle-original")
                second = await allowance.reserve(str(student_id), "ai_search", "release-original")
                assert first is not None and second is not None
                options = expect_json(await api.get(ALLOWANCE, headers=student))
                assert options == {
                    "remaining_runs": 0,
                    "credit_balance": 30,
                    "extra_cv_adaptor_run_cost": 8,
                    "can_buy_extra_cv_adaptor_run": True,
                }
                paid = await runs.reserve(student_id, "original-price", confirmed_cost=8)
                assert await balance(api, student) == 22

                await update_settings(
                    api, admin, {"monthly_limit": 1, "extra_cv_adaptor_run_cost": 13}
                )
                options = expect_json(await api.get(ALLOWANCE, headers=student))
                assert options["remaining_runs"] == 0
                assert options["extra_cv_adaptor_run_cost"] == 13
                assert options["can_buy_extra_cv_adaptor_run"]
                assert (
                    await allowance.reserve(str(student_id), "ai_search", "over-new-limit") is None
                )
                with pytest.raises(PaidRunConfirmationRequired) as rejected:
                    await runs.reserve(student_id, "stale-confirmation", confirmed_cost=8)
                assert rejected.value.cost == 13

                await allowance.settle(first)
                await allowance.release(second)
                await runs.finish(paid, succeeded=True)
                assert await balance(api, student) == 22
                assert (
                    await allowance.reserve(str(student_id), "ai_search", "limit-still-used")
                    is None
                )
                pending = await runs.reserve(student_id, "updated-price", confirmed_cost=13)
                assert await balance(api, student) == 9

                await update_settings(
                    api,
                    admin,
                    {
                        "monthly_limit": 3,
                        "extra_cv_adaptor_run_cost": 19,
                        "ai_feature.cv_adaptor": False,
                    },
                )
                await runs.finish(pending, succeeded=False)
                options = expect_json(await api.get(ALLOWANCE, headers=student))
                assert options == {
                    "remaining_runs": 2,
                    "credit_balance": 22,
                    "extra_cv_adaptor_run_cost": 19,
                    "can_buy_extra_cv_adaptor_run": False,
                }
                fresh = await allowance.reserve(str(student_id), "ai_search", "raised-limit")
                assert fresh is not None
                await allowance.release(fresh)

            assert {
                row["id"]: (row["state"], row["cost"], row["balance"])
                for row in await pool.fetch(
                    "SELECT r.id, r.state, r.cost, a.balance "
                    "FROM credit_cv_runs r LEFT JOIN credit_accounts a ON a.key=r.escrow_key "
                    "WHERE r.user_id=$1",
                    student_id,
                )
            } == {paid: ("succeeded", 8, 0), pending: ("failed", 13, 0)}
            assert {
                row["id"]: row["state"]
                for row in await pool.fetch(
                    "SELECT id,state FROM ai_allowance_reservations WHERE user_id=$1", student_id
                )
            } == {UUID(first): "settled", UUID(second): "released", UUID(fresh): "released"}
            assert tuple(
                await pool.fetchrow(
                    "SELECT reserved_count,used_count FROM ai_monthly_usage WHERE user_id=$1",
                    student_id,
                )
            ) == (0, 1)
            assert not await pool.fetch(
                "SELECT event_key FROM credit_entries GROUP BY event_key "
                "HAVING count(*)<>2 OR sum(amount)<>0"
            )
    finally:
        await engine.dispose()


def settings_and_credit_state(database):
    tables = (
        "app_settings",
        "admin_audit_events",
        "ai_monthly_usage",
        "ai_allowance_reservations",
        "credit_accounts",
        "credit_entries",
        "credit_transactions",
        "credit_reward_events",
        "credit_question_boosts",
        "credit_cv_runs",
        "credit_notification_outbox",
    )
    return {
        table: query(database, f"SELECT to_jsonb(r) FROM {table} r ORDER BY to_jsonb(r)::text")
        for table in tables
    }


async def test_invalid_and_unauthorized_settings_writes_leave_persisted_state_untouched(database):
    admin_id, admin_email = account(database, "admin")
    _, student_email = account(database, "student")
    _, owner_email = account(database, "owner")
    async with running_api(database) as (_, api):
        admin = await login(api, admin_email)
        student = await login(api, student_email)
        owner = await login(api, owner_email)
        await update_settings(api, admin, {"monthly_limit": 4})
        await question(api, student)
        before = settings_and_credit_state(database)

        for key, value, error in (
            ("monthly_limit", -1, "invalid_setting_value"),
            ("answer_upvote_reward", True, "invalid_setting_value"),
            ("extra_cv_adaptor_run_cost", 2_147_483_648, "invalid_setting_value"),
            ("minimum_question_boost", 0, "invalid_setting_value"),
            ("ai_feature.cv_adaptor", 1, "invalid_setting_value"),
            ("unknown", 5, "unknown_setting"),
        ):
            response = await api.patch(f"{SETTINGS}/{key}", headers=admin, json={"value": value})
            detail = expect_json(response, 422)["error"]
            assert detail["fields"][0]["code"] == error

        for actor, status in (({}, 401), (student, 403), (owner, 403)):
            response = await api.patch(
                f"{SETTINGS}/monthly_limit", headers=actor, json={"value": 0}
            )
            assert response.status_code == status
        assert settings_and_credit_state(database) == before
        assert expect_json(await api.get(ALLOWANCE, headers=student))["remaining_runs"] == 4

        [audit] = expect_json(
            await api.get(
                "/admin/audit-events", headers=admin, params={"action": "settings.update"}
            )
        )["items"]
        assert (audit["admin_id"], audit["target_type"], audit["target_ref"]) == (
            str(admin_id),
            "app_setting",
            "monthly_limit",
        )
        [persisted] = query(
            database,
            "SELECT id, admin_id, action, target_type, target_ref FROM admin_audit_events",
        )
        assert dict(persisted) == {
            "id": UUID(audit["id"]),
            "admin_id": admin_id,
            "action": "settings.update",
            "target_type": "app_setting",
            "target_ref": "monthly_limit",
        }
