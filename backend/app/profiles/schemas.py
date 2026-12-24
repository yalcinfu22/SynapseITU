"""HTTP response schemas for student profiles (ADR-0004)."""

from pydantic import BaseModel, Field

from app.profiles.models import ProfileData
from app.profiles.service import ProfileResult


class ProfileCompletenessOut(BaseModel):
    """Server-calculated completeness information."""

    completed_sections: int = Field(ge=0, le=5)
    total_sections: int = Field(default=5, ge=5, le=5)
    percentage: int = Field(ge=0, le=100)
    qualifies_for_reward: bool


class ProfileOut(ProfileData):
    """Editable profile sections and derived completeness."""

    completeness: ProfileCompletenessOut

    @classmethod
    def of(cls, result: ProfileResult) -> "ProfileOut":
        completeness = result.completeness

        return cls(
            **result.profile.model_dump(),
            completeness=ProfileCompletenessOut(
                completed_sections=completeness.completed_sections,
                total_sections=completeness.total_sections,
                percentage=completeness.percentage,
                qualifies_for_reward=completeness.qualifies_for_reward,
            ),
        )
