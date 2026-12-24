"""Student profile orchestration (FR-17, FR-18).

The caller owns the transaction boundary. Profile persistence
and reward issuance must participate in that same transaction
or an equivalent durable atomicity mechanism.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.profiles.completeness import ProfileCompleteness
from app.profiles.models import ProfileData
from app.profiles.repository import ProfileRepository
from app.profiles.updates import (
    ProfileUpdate,
    apply_profile_update,
    profile_completeness,
)


class ProfileAccessDenied(PermissionError):
    """The account is not eligible to access its student profile."""


class ProfileReward(Protocol):
    """Port for the shared, idempotent profile completion reward."""

    async def reward_profile(self, user_id: UUID) -> None:
        """Ensure the qualifying student's reward is issued once."""
        ...


@dataclass(frozen=True)
class ProfileResult:
    """Profile data and its calculated completeness."""

    profile: ProfileData
    completeness: ProfileCompleteness


class ProfileService:
    """Manage profile operations without owning database transactions."""

    def __init__(
        self,
        repository: ProfileRepository,
        reward: ProfileReward,
    ) -> None:
        self._repository = repository
        self._reward = reward

    async def _require_student(self, user_id: UUID) -> None:
        if not await self._repository.lock_student(user_id):
            raise ProfileAccessDenied("Student account is not eligible to access a profile.")

    @staticmethod
    def _result(profile: ProfileData) -> ProfileResult:
        return ProfileResult(
            profile=profile,
            completeness=profile_completeness(profile),
        )

    async def get(self, user_id: UUID) -> ProfileResult:
        """Read a profile without creating a missing database row."""
        await self._require_student(user_id)

        current = await self._repository.get(user_id)

        if current is None:
            current = ProfileData()

        return self._result(current)

    async def update(
        self,
        user_id: UUID,
        update: ProfileUpdate,
    ) -> ProfileResult:
        """Apply validated changes and request any qualifying reward."""
        await self._require_student(user_id)

        current = await self._repository.get(user_id)

        if current is None:
            current = ProfileData()

        if not update.model_fields_set:
            return self._result(current)

        updated = apply_profile_update(current, update)
        result = self._result(updated)

        await self._repository.save(user_id, updated)

        if result.completeness.qualifies_for_reward:
            await self._reward.reward_profile(user_id)

        return result
