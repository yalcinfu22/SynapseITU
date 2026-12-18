"""Profile service orchestration (FR-17, FR-18)."""

from unittest.mock import Mock, call, create_autospec
from uuid import uuid4

import pytest

from app.profiles.models import ProfileData
from app.profiles.repository import ProfileRepository
from app.profiles.service import (
    ProfileAccessDenied,
    ProfileReward,
    ProfileService,
)
from app.profiles.updates import ProfileUpdate

EDUCATION = {
    "institution": "Example University",
    "degree_level": "bachelor_student",
    "field": "Computer Engineering",
    "start_date": "2024-09-01",
}

PROJECT = {
    "title": "Research platform",
    "description": "A student opportunity platform.",
}


@pytest.fixture
def student():
    return uuid4()


@pytest.fixture
def repository():
    repo = create_autospec(
        ProfileRepository,
        instance=True,
    )
    repo.lock_student.return_value = True
    repo.get.return_value = None
    repo.save.return_value = None
    return repo


@pytest.fixture
def reward():
    port = create_autospec(
        ProfileReward,
        instance=True,
    )
    port.reward_profile.return_value = None
    return port


@pytest.fixture
def service(repository, reward):
    return ProfileService(repository, reward)


@pytest.fixture
def qualifying_profile():
    return ProfileData(
        education=[EDUCATION],
        skills=["Python"],
        projects=[PROJECT],
        interests=["Research"],
    )


async def test_get_missing_profile_returns_empty_without_saving(
    service,
    repository,
    reward,
    student,
):
    result = await service.get(student)

    assert result.profile == ProfileData()
    assert result.completeness.percentage == 0
    assert result.completeness.qualifies_for_reward is False

    repository.lock_student.assert_awaited_once_with(student)
    repository.get.assert_awaited_once_with(student)
    repository.save.assert_not_awaited()
    reward.reward_profile.assert_not_awaited()


async def test_get_existing_profile(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
):
    repository.get.return_value = qualifying_profile

    result = await service.get(student)

    assert result.profile == qualifying_profile
    assert result.completeness.percentage == 80
    assert result.completeness.qualifies_for_reward is True

    repository.save.assert_not_awaited()
    reward.reward_profile.assert_not_awaited()


@pytest.mark.parametrize("operation", ["get", "update"])
async def test_invalid_account_is_denied(
    service,
    repository,
    reward,
    student,
    operation,
):
    repository.lock_student.return_value = False

    with pytest.raises(ProfileAccessDenied):
        if operation == "get":
            await service.get(student)
        else:
            await service.update(
                student,
                ProfileUpdate(skills=["Python"]),
            )

    repository.get.assert_not_awaited()
    repository.save.assert_not_awaited()
    reward.reward_profile.assert_not_awaited()


async def test_first_update_creates_profile(
    service,
    repository,
    reward,
    student,
):
    result = await service.update(
        student,
        ProfileUpdate(skills=["Python"]),
    )

    assert result.profile.skills == ["Python"]
    assert result.completeness.percentage == 20

    repository.save.assert_awaited_once_with(
        student,
        result.profile,
    )
    reward.reward_profile.assert_not_awaited()


async def test_partial_update_preserves_existing_sections(
    service,
    repository,
    student,
):
    repository.get.return_value = ProfileData(
        education=[EDUCATION],
        skills=["Python"],
    )

    result = await service.update(
        student,
        ProfileUpdate(interests=["Research"]),
    )

    assert result.profile.education[0].institution == ("Example University")
    assert result.profile.skills == ["Python"]
    assert result.profile.interests == ["Research"]
    assert result.completeness.percentage == 60

    repository.save.assert_awaited_once_with(
        student,
        result.profile,
    )


async def test_qualifying_update_obeys_operation_order(
    service,
    repository,
    reward,
    student,
):
    repository.get.return_value = ProfileData(
        education=[EDUCATION],
        skills=["Python"],
        projects=[PROJECT],
    )

    operations = Mock()
    operations.attach_mock(repository, "repository")
    operations.attach_mock(reward, "reward")

    result = await service.update(
        student,
        ProfileUpdate(interests=["Research"]),
    )

    assert result.completeness.percentage == 80
    assert result.completeness.qualifies_for_reward is True

    assert operations.mock_calls == [
        call.repository.lock_student(student),
        call.repository.get(student),
        call.repository.save(student, result.profile),
        call.reward.reward_profile(student),
    ]


async def test_already_qualifying_profile_uses_idempotent_reward_port(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
):
    repository.get.return_value = qualifying_profile

    result = await service.update(
        student,
        ProfileUpdate(skills=["Python", "SQL"]),
    )

    assert result.completeness.qualifies_for_reward is True

    reward.reward_profile.assert_awaited_once_with(student)


async def test_clearing_required_section_does_not_trigger_reward(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
):
    repository.get.return_value = qualifying_profile

    result = await service.update(
        student,
        ProfileUpdate(education=[]),
    )

    assert result.completeness.percentage == 60
    assert result.completeness.qualifies_for_reward is False

    repository.save.assert_awaited_once_with(
        student,
        result.profile,
    )
    reward.reward_profile.assert_not_awaited()


@pytest.mark.parametrize("existing", [False, True])
async def test_empty_update_has_no_side_effects(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
    existing,
):
    current = qualifying_profile if existing else None
    repository.get.return_value = current

    result = await service.update(
        student,
        ProfileUpdate(),
    )

    assert result.profile == (qualifying_profile if existing else ProfileData())

    repository.save.assert_not_awaited()
    reward.reward_profile.assert_not_awaited()


async def test_persistence_failure_prevents_reward(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
):
    repository.get.return_value = qualifying_profile
    repository.save.side_effect = RuntimeError("Persistence unavailable")

    with pytest.raises(
        RuntimeError,
        match="Persistence unavailable",
    ):
        await service.update(
            student,
            ProfileUpdate(skills=["SQL"]),
        )

    reward.reward_profile.assert_not_awaited()


async def test_reward_failure_is_not_swallowed(
    service,
    repository,
    reward,
    student,
    qualifying_profile,
):
    repository.get.return_value = qualifying_profile
    reward.reward_profile.side_effect = RuntimeError("Reward unavailable")

    with pytest.raises(
        RuntimeError,
        match="Reward unavailable",
    ):
        await service.update(
            student,
            ProfileUpdate(skills=["SQL"]),
        )

    repository.save.assert_awaited_once()
    reward.reward_profile.assert_awaited_once_with(student)
