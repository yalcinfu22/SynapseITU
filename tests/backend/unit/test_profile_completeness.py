"""Profile completeness and reward qualification (FR-18, US-14)."""

from itertools import product

import pytest

from app.profiles.completeness import calculate_completeness


@pytest.mark.parametrize(
    ("education", "skills", "projects", "interests", "preferences"),
    list(product((False, True), repeat=5)),
)
def test_all_section_combinations(
    education: bool,
    skills: bool,
    projects: bool,
    interests: bool,
    preferences: bool,
):
    result = calculate_completeness(
        education=education,
        skills=skills,
        projects=projects,
        interests=interests,
        preferences=preferences,
    )

    completed = sum((education, skills, projects, interests, preferences))

    assert result.completed_sections == completed
    assert result.total_sections == 5
    assert result.percentage == completed * 20

    assert result.qualifies_for_reward == (completed >= 4 and education and skills)


def test_empty_profile():
    result = calculate_completeness(
        education=False,
        skills=False,
        projects=False,
        interests=False,
        preferences=False,
    )

    assert result.percentage == 0
    assert result.qualifies_for_reward is False


def test_complete_profile():
    result = calculate_completeness(
        education=True,
        skills=True,
        projects=True,
        interests=True,
        preferences=True,
    )

    assert result.percentage == 100
    assert result.qualifies_for_reward is True


@pytest.mark.parametrize(
    ("education", "skills"),
    [(False, True), (True, False)],
)
def test_eighty_percent_without_required_section_does_not_qualify(
    education: bool,
    skills: bool,
):
    result = calculate_completeness(
        education=education,
        skills=skills,
        projects=True,
        interests=True,
        preferences=True,
    )

    assert result.percentage == 80
    assert result.qualifies_for_reward is False


def test_four_sections_including_education_and_skills_qualify():
    result = calculate_completeness(
        education=True,
        skills=True,
        projects=True,
        interests=True,
        preferences=False,
    )

    assert result.percentage == 80
    assert result.qualifies_for_reward is True
