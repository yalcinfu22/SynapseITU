"""Adapt structured student profiles to the eligibility engine (WBS-7.1)."""

from uuid import UUID

from app.eligibility.models import Education, Language, Profile
from app.profiles.models import ProfileData
from app.profiles.repository import ProfileRepository


def to_eligibility_profile(
    user_id: UUID,
    profile: ProfileData,
) -> Profile:
    """Map validated profile data without inventing eligibility evidence."""
    return Profile(
        student_id=str(user_id),
        education=[
            Education(
                degree_level=entry.degree_level,
                field=entry.field,
                grade=entry.grade,
                grade_scale=entry.grade_scale,
            )
            for entry in profile.education
        ],
        skills=list(profile.skills),
        languages=[Language(code=entry.code, level=entry.level) for entry in profile.languages],
    )


class EligibilityProfileReader:
    """Read structured profiles for eligibility and application consumers.

    The caller owns the repository transaction and authorization.
    Missing profile rows remain distinguishable from empty profiles.
    """

    def __init__(
        self,
        repository: ProfileRepository,
    ) -> None:
        self._repository = repository

    async def profile(
        self,
        student_id: UUID | str,
    ) -> Profile | None:
        """Return eligibility data for the supplied student identity."""
        user_id = student_id if isinstance(student_id, UUID) else UUID(student_id)

        stored = await self._repository.get(user_id)

        if stored is None:
            return None

        return to_eligibility_profile(user_id, stored)
