"""FR-18: a student's first qualifying profile earns exactly one reward."""

import asyncio
from uuid import uuid4

import asyncpg
import httpx
import pytest
from postgres import add_user, drop_database, new_database, requires_postgres, url
from sqlalchemy import make_url

from app.auth.browser import CookieTransport
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig, create_access_token
from app.credits.profile_runtime import bind_profile_reward
from app.db import async_database_url
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database()
    try:
        yield name
    finally:
        drop_database(name)


async def test_concurrent_saves_retries_and_recompletion_reward_once(database, tmp_path):
    student, jti, storage_id = uuid4(), uuid4(), uuid4()
    add_user(database, student, "student")
    tokens = AccessTokenConfig(b"synthetic-test-only-profile-reward-key", "test", "test")
    (tmp_path / ".cv-storage-id").write_text(str(storage_id), encoding="ascii")
    app = create_app(
        database_url=url(database),
        auth=AuthSettings(tokens, CookieTransport("https://example.test")),
        profile_config=ProfileRuntimeConfig(
            database_url=make_url(async_database_url(url(database))),
            storage_root=tmp_path,
            storage_id=storage_id,
            consent_policy=CvConsentPolicy(revision="test", external_services=()),
        ),
        profile_reward_factory=bind_profile_reward,
        run_profile_workers=False,
    )
    db = await asyncpg.connect(url(database))
    try:
        await db.execute("UPDATE users SET verified_at=now() WHERE id=$1", student)
        await db.execute(
            """INSERT INTO auth_sessions (id, user_id, access_jti, expires_at)
               VALUES ($1, $2, $3, now() + interval '1 hour')""",
            uuid4(),
            student,
            jti,
        )
        token = create_access_token(student, tokens, token_id=jti)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="https://example.test",
                headers={"Authorization": f"Bearer {token}"},
            ) as client,
        ):

            async def save(fields, qualifies):
                response = await client.patch("/profiles/me", json=fields)
                assert response.status_code == 200, response.text
                assert response.json()["completeness"]["qualifies_for_reward"] is qualifies

            async def check_reward():
                rows = await db.fetch(
                    """SELECT a.balance, e.amount FROM credit_accounts a
                       JOIN credit_reward_events e ON e.account_key=a.key
                       WHERE a.user_id=$1 AND e.kind='profile'""",
                    student,
                )
                assert [tuple(row) for row in rows] == [(10, 10)]

            await save(
                {
                    "education": [
                        {
                            "institution": "ITU",
                            "degree_level": "bachelor_student",
                            "field": "Computer Engineering",
                            "start_date": "2023-09-01",
                        }
                    ],
                    "skills": ["Python"],
                    "projects": [{"title": "Project", "description": "Synthetic project"}],
                },
                False,
            )
            assert not await db.fetchval(
                "SELECT EXISTS(SELECT 1 FROM credit_reward_events WHERE kind='profile')"
            )
            completing = {"interests": ["Robotics"]}
            # Hold the student's row until the database observes contending writes.
            tasks = []
            try:
                async with db.transaction():
                    await db.execute("SELECT id FROM users WHERE id=$1 FOR UPDATE", student)
                    tasks = [asyncio.create_task(save(completing, True)) for _ in range(4)]
                    async with asyncio.timeout(10):
                        while (
                            await db.fetchval(
                                """SELECT count(*) FROM pg_stat_activity
                               WHERE datname=current_database() AND wait_event_type='Lock'
                               AND state='active'"""
                            )
                            < 2
                        ):
                            # PostgreSQL caches statistics until the transaction ends.
                            await db.execute("SELECT pg_stat_clear_snapshot()")
                            await asyncio.sleep(0.02)
            finally:
                await asyncio.gather(*tasks)
            await check_reward()
            await save(completing, True)
            await save({"interests": []}, False)
            await save(completing, True)
            await check_reward()
    finally:
        await db.close()
