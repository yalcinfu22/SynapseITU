"""Partial profile updates and validated completeness (FR-17, FR-18)."""

from app.profiles.completeness import (
    ProfileCompleteness,
    calculate_completeness,
)
from app.profiles.models import ProfileData


class ProfileUpdate(ProfileData):
    """Section-level PATCH payload.

    Omitted sections remain unchanged. Explicit empty
    sections clear their previous values. Null sections
    and unexpected fields are rejected by ProfileData.
    """


def apply_profile_update(
    current: ProfileData,
    update: ProfileUpdate,
) -> ProfileData:
    """Return a validated profile without mutating the original."""
    data = current.model_dump()

    changes = update.model_dump(exclude_unset=True)

    data.update(changes)

    return ProfileData.model_validate(data)


def profile_completeness(
    profile: ProfileData,
) -> ProfileCompleteness:
    """Calculate completeness from validated, populated sections."""
    return calculate_completeness(
        education=bool(profile.education),
        skills=bool(profile.skills),
        projects=bool(profile.projects),
        interests=bool(profile.interests),
        preferences=bool(
            profile.preferences.locations
            or profile.preferences.opportunity_types
            or profile.preferences.work_time
        ),
    )
