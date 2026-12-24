"""PostgreSQL profile persistence (FR-17, FR-18, FR-09)."""

import asyncio
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import create_autospec
from uuid import UUID, uuid4

import pytest
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from test_database_baseline import alembic, psql

from app.profiles.db_repository import SqlProfileRepository
from app.profiles.eligibility_adapter import EligibilityProfileReader
from app.profiles.models import ProfileData
from app.profiles.service import ProfileReward, ProfileService
from app.profiles.updates import ProfileUpdate, apply_profile_update

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]

EDUCATION = {
    "institution": "Example University",
    "degree_level": "bachelor_student",
    "field": "Computer Engineering",
    "start_date": "2024-09-01",
}


@pytest.fixture(scope="module")
def profile_database_url():
    """Use a disposable database, never the development database."""
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    config = json.loads(result.stdout)["services"]["db"]
    environment = config["environment"]

    port = next(item["published"] for item in config["ports"] if item["target"] == 5432)

    name = f"synapseitu_test_{uuid4().hex}"

    url = URL.create(
        drivername="postgresql+asyncpg",
        username=environment["POSTGRES_USER"],
        password=environment["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=int(port),
        database=name,
    )

    psql(
        "postgres",
        "-c",
        f"CREATE DATABASE {name} TEMPLATE template0",
    )

    try:
        # The newest schema: the languages section came after the baseline.
        alembic(name, "upgrade", "head")
        yield url
    finally:
        psql(
            "postgres",
            "-c",
            f"DROP DATABASE {name} WITH (FORCE)",
        )


@pytest.fixture
async def sessions(profile_database_url):
    engine = create_async_engine(profile_database_url)

    try:
        yield async_sessionmaker(
            engine,
            expire_on_commit=False,
        )
    finally:
        await engine.dispose()


@pytest.fixture
def new_user(sessions):
    async def create(
        *,
        role="student",
        verified=True,
        suspended=False,
    ) -> UUID:
        user_id = uuid4()

        async with sessions.begin() as session:
            await session.execute(
                text(
                    """
                    INSERT INTO users (
                        id, email, name, password_hash, role,
                        verified_at, suspended_at
                    )
                    VALUES (
                        :id, :email, 'Test User',
                        'fixture-hash', :role,
                        CASE WHEN :verified
                            THEN CURRENT_TIMESTAMP
                        END,
                        CASE WHEN :suspended
                            THEN CURRENT_TIMESTAMP
                        END
                    )
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id}@example.test",
                    "role": role,
                    "verified": verified,
                    "suspended": suspended,
                },
            )

        return user_id

    return create


@pytest.fixture
async def student(new_user):
    return await new_user()


@pytest.fixture
def complete_profile():
    return ProfileData(
        education=[EDUCATION],
        skills=["Python", "SQL"],
        projects=[
            {
                "title": "Research platform",
                "description": "A student platform.",
            }
        ],
        interests=["Machine Learning"],
        preferences={
            "locations": ["Istanbul"],
            "opportunity_types": ["research"],
        },
    )


async def test_missing_profile_returns_none(sessions, student):
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) is None


async def test_profile_round_trip(
    sessions,
    student,
    complete_profile,
):
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(student, complete_profile)

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) == complete_profile


async def test_save_replaces_existing_profile(
    sessions,
    student,
    complete_profile,
):
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(student, complete_profile)

    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(skills=["Rust"]),
    )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(student, updated)

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) == updated

        result = await session.execute(
            text(
                """
                SELECT count(*)
                FROM student_profiles
                WHERE user_id = :id
                """
            ),
            {"id": student},
        )

        assert result.scalar_one() == 1


async def test_profiles_are_isolated(
    sessions,
    student,
    new_user,
):
    other = await new_user()

    first = ProfileData(skills=["Python"])
    second = ProfileData(skills=["Java"])

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(student, first)
        await repository.save(other, second)

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(
            student,
            ProfileData(skills=["Rust"]),
        )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(other) == second
        assert await repository.get(student) == ProfileData(skills=["Rust"])


async def test_failed_transaction_rolls_back(
    sessions,
    student,
):
    original = ProfileData(skills=["Python"])

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(student, original)

    with pytest.raises(RuntimeError, match="abort"):
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)

            await repository.save(
                student,
                ProfileData(skills=["Rust"]),
            )

            raise RuntimeError("abort")

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) == original


@pytest.mark.parametrize(
    "account_state",
    ["missing", "unverified", "suspended", "owner"],
)
async def test_invalid_accounts_cannot_save_profiles(
    sessions,
    new_user,
    account_state,
):
    if account_state == "missing":
        user_id = uuid4()
    elif account_state == "unverified":
        user_id = await new_user(verified=False)
    elif account_state == "suspended":
        user_id = await new_user(suspended=True)
    else:
        user_id = await new_user(role="owner")

    with pytest.raises(PermissionError):
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)

            assert not await repository.lock_student(user_id)

            await repository.save(
                user_id,
                ProfileData(skills=["Python"]),
            )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(user_id) is None


async def test_deleted_student_profile_cannot_be_recreated(
    sessions,
    student,
):
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(
            student,
            ProfileData(skills=["Python"]),
        )

    async with sessions.begin() as session:
        await session.execute(
            text("DELETE FROM users WHERE id = :id"),
            {"id": student},
        )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) is None
        assert not await repository.lock_student(student)

    with pytest.raises(PermissionError):
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)

            await repository.save(
                student,
                ProfileData(skills=["Rust"]),
            )


async def test_concurrent_updates_preserve_both_sections(
    sessions,
    student,
):
    """The second writer must read after acquiring the user lock."""
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        await repository.save(
            student,
            ProfileData(skills=["Python"]),
        )

    loop = asyncio.get_running_loop()
    second_pid = loop.create_future()

    async def update_interests():
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)

            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            second_pid.set_result(pid)

            assert await repository.lock_student(student)

            current = await repository.get(student)
            assert current is not None

            updated = apply_profile_update(
                current,
                ProfileUpdate(interests=["Research"]),
            )

            await repository.save(student, updated)

    task = None

    try:
        async with asyncio.timeout(15):
            async with sessions.begin() as session:
                repository = SqlProfileRepository(session)

                assert await repository.lock_student(student)

                current = await repository.get(student)
                assert current is not None

                task = asyncio.create_task(update_interests())

                pid = await second_pid

                while True:
                    blocked = await session.scalar(
                        text(
                            """
                            SELECT pg_backend_pid() =
                                ANY(pg_blocking_pids(:pid))
                            """
                        ),
                        {"pid": pid},
                    )

                    if blocked:
                        break

                    await asyncio.sleep(0.025)

                updated = apply_profile_update(
                    current,
                    ProfileUpdate(skills=["Python", "SQL"]),
                )

                await repository.save(student, updated)

            await task

    finally:
        if task is not None:
            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True,
            )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        final = await repository.get(student)

        assert final is not None
        assert final.skills == ["Python", "SQL"]
        assert final.interests == ["Research"]


@pytest.mark.parametrize("existing", [False, True])
async def test_reward_failure_rolls_back_profile_update(
    sessions,
    student,
    complete_profile,
    existing,
):
    """A failed reward must not leave a qualifying profile committed."""
    original = ProfileData(skills=["Python"]) if existing else None

    if original is not None:
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)

            await repository.save(student, original)

    reward = create_autospec(
        ProfileReward,
        instance=True,
    )

    with pytest.raises(RuntimeError, match="Reward unavailable"):
        async with sessions.begin() as session:
            repository = SqlProfileRepository(session)
            service = ProfileService(repository, reward)

            async def fail_reward(user_id):
                assert user_id == student

                # The profile has already been written inside
                # the transaction when reward issuance fails.
                assert await repository.get(student) == complete_profile

                raise RuntimeError("Reward unavailable")

            reward.reward_profile.side_effect = fail_reward

            await service.update(
                student,
                ProfileUpdate.model_validate(complete_profile.model_dump()),
            )

    reward.reward_profile.assert_awaited_once_with(student)

    # A separate transaction must observe the original state.
    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)

        assert await repository.get(student) == original


async def test_committed_profile_is_visible_to_eligibility_reader(
    sessions,
    student,
    complete_profile,
):
    """Connect the profile service, database and eligibility adapter."""
    reward = create_autospec(
        ProfileReward,
        instance=True,
    )
    reward.reward_profile.return_value = None

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)
        reader = EligibilityProfileReader(repository)

        assert await reader.profile(student) is None

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)
        service = ProfileService(repository, reward)

        result = await service.update(
            student,
            ProfileUpdate.model_validate(complete_profile.model_dump()),
        )

        assert result.profile == complete_profile
        assert result.completeness.percentage == 100
        assert result.completeness.qualifies_for_reward is True

    reward.reward_profile.assert_awaited_once_with(student)

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)
        reader = EligibilityProfileReader(repository)

        profile = await reader.profile(str(student))

        assert profile is not None
        assert profile.student_id == str(student)
        assert profile.skills == complete_profile.skills
        assert len(profile.education) == len(complete_profile.education)

        for actual, expected in zip(
            profile.education,
            complete_profile.education,
            strict=True,
        ):
            assert actual.degree_level == expected.degree_level
            assert actual.field == expected.field
            assert actual.grade == expected.grade
            assert actual.grade_scale == expected.grade_scale


async def test_languages_are_stored_and_reach_the_eligibility_reader(
    sessions,
    student,
):
    """The languages section has its own column; eligibility reads it (WBS-7.1)."""
    reward = create_autospec(ProfileReward, instance=True)
    reward.reward_profile.return_value = None

    async with sessions.begin() as session:
        service = ProfileService(SqlProfileRepository(session), reward)
        await service.update(
            student,
            ProfileUpdate(languages=[{"code": "EN", "level": "b2"}, {"code": "tr", "level": "C2"}]),
        )

    async with sessions.begin() as session:
        repository = SqlProfileRepository(session)
        stored = await repository.get(student)
        profile = await EligibilityProfileReader(repository).profile(student)

    assert stored is not None
    assert [(entry.code, entry.level) for entry in stored.languages] == [("en", "B2"), ("tr", "C2")]
    assert profile is not None
    assert [(entry.code, entry.level) for entry in profile.languages] == [
        ("en", "B2"),
        ("tr", "C2"),
    ]
