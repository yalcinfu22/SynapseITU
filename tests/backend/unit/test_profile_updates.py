"""Profile updates and validated completeness (FR-17, FR-18)."""

import pytest
from pydantic import ValidationError

from app.profiles.models import ProfileData
from app.profiles.updates import (
    ProfileUpdate,
    apply_profile_update,
    profile_completeness,
)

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
def complete_profile():
    return ProfileData(
        education=[EDUCATION],
        skills=["Python"],
        projects=[PROJECT],
        interests=["Machine Learning"],
        preferences={
            "locations": ["Istanbul"],
            "opportunity_types": ["research"],
        },
    )


def test_empty_profile_has_zero_completeness():
    result = profile_completeness(ProfileData())

    assert result.completed_sections == 0
    assert result.percentage == 0
    assert result.qualifies_for_reward is False


def test_complete_profile_has_full_completeness(complete_profile):
    result = profile_completeness(complete_profile)

    assert result.completed_sections == 5
    assert result.percentage == 100
    assert result.qualifies_for_reward is True


@pytest.mark.parametrize(
    "preferences",
    [
        {},
        {"locations": [], "opportunity_types": []},
    ],
)
def test_empty_preferences_do_not_count(preferences):
    profile = ProfileData(preferences=preferences)

    assert profile_completeness(profile).percentage == 0


@pytest.mark.parametrize(
    "preferences",
    [
        {"locations": ["Istanbul"]},
        {"opportunity_types": ["research"]},
        {"work_time": "part_time"},
    ],
)
def test_populated_preferences_count_as_one_section(preferences):
    profile = ProfileData(preferences=preferences)

    assert profile_completeness(profile).percentage == 20


@pytest.mark.parametrize(
    "section",
    ["education", "skills", "projects", "interests", "preferences"],
)
def test_reward_qualification_after_clearing_section(
    complete_profile,
    section,
):
    empty = {} if section == "preferences" else []

    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(**{section: empty}),
    )

    result = profile_completeness(updated)

    assert result.percentage == 80
    assert result.qualifies_for_reward == (section not in {"education", "skills"})


def test_partial_update_preserves_omitted_sections(complete_profile):
    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(skills=["Python", "SQL"]),
    )

    assert updated.skills == ["Python", "SQL"]
    assert updated.education == complete_profile.education
    assert updated.projects == complete_profile.projects
    assert updated.interests == complete_profile.interests
    assert updated.preferences == complete_profile.preferences


def test_update_does_not_mutate_original_profile(complete_profile):
    original = complete_profile.model_dump()

    apply_profile_update(
        complete_profile,
        ProfileUpdate(skills=["SQL"]),
    )

    assert complete_profile.model_dump() == original


def test_updated_profile_has_independent_nested_data(complete_profile):
    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(),
    )

    updated.skills.append("SQL")
    updated.preferences.locations.append("Ankara")
    updated.education[0].institution = "Another University"

    assert complete_profile.skills == ["Python"]
    assert complete_profile.preferences.locations == ["Istanbul"]
    assert complete_profile.education[0].institution == ("Example University")


def test_empty_update_preserves_profile(complete_profile):
    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(),
    )

    assert updated == complete_profile
    assert updated is not complete_profile


@pytest.mark.parametrize(
    "section",
    ["education", "skills", "projects", "interests", "preferences"],
)
def test_explicit_null_update_is_rejected(section):
    with pytest.raises(ValidationError):
        ProfileUpdate(**{section: None})


@pytest.mark.parametrize(
    "changes",
    [
        {"skills": ["   "]},
        {"education": [{"institution": "University"}]},
        {"projects": [{"title": "Project", "description": ""}]},
        {"interests": [123]},
        {"preferences": {"locations": [""]}},
        {"user_id": "another-student"},
        {"credits": 1000},
        {"completeness": 100},
    ],
)
def test_invalid_updates_are_rejected(changes):
    with pytest.raises(ValidationError):
        ProfileUpdate(**changes)


def test_explicit_empty_list_clears_section(complete_profile):
    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(skills=[]),
    )

    assert updated.skills == []
    assert updated.education == complete_profile.education
    assert complete_profile.skills == ["Python"]


def test_preferences_update_replaces_entire_section(complete_profile):
    updated = apply_profile_update(
        complete_profile,
        ProfileUpdate(preferences={"locations": ["Ankara"]}),
    )

    assert updated.preferences.locations == ["Ankara"]
    assert updated.preferences.opportunity_types == []


def test_update_can_complete_an_incomplete_profile():
    profile = ProfileData(
        education=[EDUCATION],
        skills=["Python"],
        projects=[PROJECT],
    )

    assert profile_completeness(profile).percentage == 60
    assert profile_completeness(profile).qualifies_for_reward is False

    updated = apply_profile_update(
        profile,
        ProfileUpdate(interests=["Research"]),
    )

    assert profile_completeness(updated).percentage == 80
    assert profile_completeness(updated).qualifies_for_reward is True


def test_update_normalizes_terms():
    updated = apply_profile_update(
        ProfileData(),
        ProfileUpdate(
            skills=["  Python  ", "python", "SQL"],
        ),
    )

    assert updated.skills == ["Python", "SQL"]


def test_update_preserves_explicit_empty_values():
    update = ProfileUpdate(skills=[], preferences={})

    payload = update.model_dump(exclude_unset=True)

    assert "skills" in payload
    assert payload["skills"] == []
    assert "preferences" in payload
    assert "education" not in payload
    assert "projects" not in payload
    assert "interests" not in payload


def test_languages_do_not_change_completeness(complete_profile):
    # FR-18 counts five sections; languages are eligibility data.
    with_languages = apply_profile_update(
        complete_profile, ProfileUpdate(languages=[{"code": "en", "level": "B2"}])
    )

    assert profile_completeness(with_languages) == profile_completeness(complete_profile)
    assert profile_completeness(ProfileData(languages=[{"code": "en", "level": "B2"}])) == (
        profile_completeness(ProfileData())
    )


def test_a_languages_update_keeps_the_other_sections(complete_profile):
    result = apply_profile_update(
        complete_profile, ProfileUpdate(languages=[{"code": "de", "level": "A2"}])
    )

    assert [(entry.code, entry.level) for entry in result.languages] == [("de", "A2")]
    assert result.skills == complete_profile.skills
    assert result.education == complete_profile.education
