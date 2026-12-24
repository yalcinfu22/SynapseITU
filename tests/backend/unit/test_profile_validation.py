"""Structured student profile validation (FR-17, FR-18)."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.profiles.models import (
    EducationEntry,
    ProfileData,
    ProfilePreferences,
    ProjectEntry,
)

VALID_EDUCATION = {
    "institution": "Example University",
    "degree_level": "bachelor_student",
    "field": "Computer Engineering",
    "start_date": "2024-09-01",
}


def test_empty_profile_has_independent_defaults():
    first = ProfileData()
    second = ProfileData()

    first.skills.append("Python")

    assert second.education == []
    assert second.skills == []
    assert second.projects == []
    assert second.interests == []
    assert second.preferences.locations == []
    assert second.preferences.opportunity_types == []


def test_valid_education_entry():
    entry = EducationEntry(
        **VALID_EDUCATION,
        grade=3.2,
        grade_scale=4.0,
    )

    assert entry.degree_level == "bachelor_student"
    assert entry.start_date == date(2024, 9, 1)
    assert entry.grade == 3.2
    assert entry.grade_scale == 4.0
    assert entry.end_date is None


@pytest.mark.parametrize(
    "degree_level",
    [
        "bachelor_student",
        "bachelor",
        "master_student",
        "master",
        "phd_student",
        "phd",
    ],
)
def test_supported_degree_levels(degree_level):
    entry = EducationEntry(**{**VALID_EDUCATION, "degree_level": degree_level})

    assert entry.degree_level == degree_level


@pytest.mark.parametrize(
    "changes",
    [
        {"institution": ""},
        {"institution": "   "},
        {"field": ""},
        {"field": "   "},
        {"degree_level": "unknown"},
        {"start_date": "not-a-date"},
        {"end_date": "2023-09-01"},
        {"grade": -1, "grade_scale": 4},
        {"grade": 4.1, "grade_scale": 4},
        {"grade": 2, "grade_scale": 0},
        {"grade": 2, "grade_scale": -4},
        {"grade": 3.2},
        {"grade_scale": 4},
        {"grade": float("nan"), "grade_scale": 4},
        {"grade": float("inf"), "grade_scale": 4},
        {"grade": True, "grade_scale": 4},
        {"grade": "3.2", "grade_scale": 4},
    ],
)
def test_invalid_education_is_rejected(changes):
    with pytest.raises(ValidationError):
        EducationEntry(**{**VALID_EDUCATION, **changes})


def test_education_text_is_trimmed():
    entry = EducationEntry(
        **{
            **VALID_EDUCATION,
            "institution": "  Example University  ",
            "field": "  Computer Engineering  ",
        }
    )

    assert entry.institution == "Example University"
    assert entry.field == "Computer Engineering"


def test_valid_project():
    project = ProjectEntry(
        title="  Research platform  ",
        description="  A student opportunity platform.  ",
    )

    assert project.title == "Research platform"
    assert project.description == ("A student opportunity platform.")


@pytest.mark.parametrize(
    "title,description",
    [
        ("", "Description"),
        ("   ", "Description"),
        ("Project", ""),
        ("Project", "   "),
    ],
)
def test_invalid_project_is_rejected(title, description):
    with pytest.raises(ValidationError):
        ProjectEntry(
            title=title,
            description=description,
        )


@pytest.mark.parametrize("section", ["skills", "interests"])
def test_terms_are_normalized_and_deduplicated(section):
    profile = ProfileData(
        **{
            section: [
                "  Python  ",
                "python",
                "Machine   Learning",
                "machine learning",
            ]
        }
    )

    assert getattr(profile, section) == [
        "Python",
        "Machine Learning",
    ]


@pytest.mark.parametrize("section", ["skills", "interests"])
@pytest.mark.parametrize("invalid", ["", "   ", 123, None])
def test_invalid_terms_are_rejected(section, invalid):
    with pytest.raises(ValidationError):
        ProfileData(**{section: [invalid]})


def test_valid_preferences():
    preferences = ProfilePreferences(
        locations=["  Istanbul  ", "istanbul", "Ankara"],
        opportunity_types=["research", "internship"],
    )

    assert preferences.locations == ["Istanbul", "Ankara"]
    assert preferences.opportunity_types == [
        "research",
        "internship",
    ]


@pytest.mark.parametrize("work_time", ["full_time", "part_time", "flexible", None])
def test_the_working_time_preference(work_time):
    assert ProfilePreferences(work_time=work_time).work_time == work_time
    assert ProfilePreferences().work_time is None  # a profile saved before it has none


@pytest.mark.parametrize(
    "changes",
    [
        {"locations": ["   "]},
        {"locations": [123]},
        {"opportunity_types": [""]},
        {"opportunity_types": [None]},
        {"work_time": "weekends"},
        {"unexpected": True},
    ],
)
def test_invalid_preferences_are_rejected(changes):
    with pytest.raises(ValidationError):
        ProfilePreferences(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"education": {}},
        {"skills": "Python"},
        {"projects": {}},
        {"interests": "Research"},
        {"preferences": []},
        {"skills": None},
        {"preferences": None},
        {"user_id": "another-student"},
        {"credits": 1000},
        {"completeness": 100},
    ],
)
def test_invalid_profile_structure_is_rejected(changes):
    with pytest.raises(ValidationError):
        ProfileData(**changes)


def test_complete_profile_can_round_trip_through_json():
    profile = ProfileData(
        education=[VALID_EDUCATION],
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

    restored = ProfileData.model_validate_json(profile.model_dump_json())

    assert restored == profile


def test_languages_are_normalized_iso_codes_with_cefr_levels():
    profile = ProfileData(
        languages=[{"code": " EN ", "level": "b2"}, {"code": "tr", "level": "C2"}]
    )

    assert [(entry.code, entry.level) for entry in profile.languages] == [
        ("en", "B2"),
        ("tr", "C2"),
    ]


@pytest.mark.parametrize(
    "entry",
    [
        {"code": "english", "level": "B2"},
        {"code": "e1", "level": "B2"},
        {"code": "zz", "level": "B2"},  # two letters, but not an ISO 639-1 code
        {"code": "QQ", "level": "B2"},
        {"code": "en", "level": "native"},
        {"code": "en"},
        {"code": "en", "level": "B2", "certificate": "IELTS"},
    ],
)
def test_invalid_language_entries_are_rejected(entry):
    with pytest.raises(ValidationError):
        ProfileData(languages=[entry])


def test_a_language_can_be_listed_once():
    with pytest.raises(ValidationError, match="once"):
        ProfileData(languages=[{"code": "en", "level": "B1"}, {"code": "EN", "level": "C1"}])
