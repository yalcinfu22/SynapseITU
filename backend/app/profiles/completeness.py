"""Profile completeness and reward qualification (FR-18, US-14)."""

from dataclasses import dataclass

TOTAL_SECTIONS = 5
REWARD_THRESHOLD = 4


@dataclass(frozen=True)
class ProfileCompleteness:
    """Calculated completeness, independent of credit issuance."""

    completed_sections: int
    total_sections: int
    percentage: int
    qualifies_for_reward: bool


def calculate_completeness(
    *,
    education: bool,
    skills: bool,
    projects: bool,
    interests: bool,
    preferences: bool,
) -> ProfileCompleteness:
    """Calculate completeness from five validated section states."""
    completed = sum((education, skills, projects, interests, preferences))

    return ProfileCompleteness(
        completed_sections=completed,
        total_sections=TOTAL_SECTIONS,
        percentage=completed * 100 // TOTAL_SECTIONS,
        qualifies_for_reward=(completed >= REWARD_THRESHOLD and education and skills),
    )
