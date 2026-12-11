"""Persistence contract for student profiles (ADR-0003)."""

from typing import Protocol
from uuid import UUID

from app.profiles.models import ProfileData


class ProfileRepository(Protocol):
    """Profile persistence within a caller-managed transaction."""

    async def get(
        self,
        user_id: UUID,
    ) -> ProfileData | None:
        """Return the stored profile, or None if absent."""
        ...

    async def lock_student(
        self,
        user_id: UUID,
    ) -> bool:
        """Lock an active, verified student's authoritative user row."""
        ...

    async def save(
        self,
        user_id: UUID,
        profile: ProfileData,
    ) -> None:
        """Persist all sections after checking the student's account."""
        ...
