"""Structured profile integration with the eligibility engine."""

from unittest.mock import create_autospec
from uuid import uuid4

import pytest

from app.eligibility.models import Education, Profile, Requirement
from app.eligibility.rules import Status, check
from app.profiles.eligibility_adapter import (
    EligibilityProfileReader,
    to_eligibility_profile,
)
from app.profiles.models import ProfileData
from app.profiles.repository import ProfileRepository

EDUCATION = {
    "institution": "Example University",
    "degree_level": "bachelor_student",
    "field": "Computer Engineering",
    "start_date": "2024-09-01",
    "grade": 3.4,
    "grade_scale": 4.0,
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
    repo.get.return_value = None
    return repo


@pytest.fixture
def reader(repository):
    return EligibilityProfileReader(repository)


def test_maps_structured_education_and_skills(student):
    source = ProfileData(
        education=[EDUCATION],
        skills=["Python", "SQL"],
    )

    result = to_eligibility_profile(student, source)

    assert isinstance(result, Profile)
    assert result.student_id == str(student)

    assert result.education == [
        Education(
            degree_level="bachelor_student",
            field="Computer Engineering",
            grade=3.4,
            grade_scale=4.0,
        )
    ]

    assert result.skills == ["Python", "SQL"]
    assert result.languages == []


def test_preserves_multiple_education_entries(student):
    second = {
        **EDUCATION,
        "degree_level": "master_student",
        "field": "Data Science",
        "grade": 85,
        "grade_scale": 100,
    }

    source = ProfileData(
        education=[EDUCATION, second],
    )

    result = to_eligibility_profile(student, source)

    assert len(result.education) == 2

    assert result.education[0].grade == 3.4
    assert result.education[0].grade_scale == 4.0

    assert result.education[1].degree_level == "master_student"
    assert result.education[1].grade == 85
    assert result.education[1].grade_scale == 100


def test_preserves_missing_grade_information(student):
    education = {
        key: value for key, value in EDUCATION.items() if key not in {"grade", "grade_scale"}
    }

    source = ProfileData(education=[education])

    result = to_eligibility_profile(student, source)

    assert result.education[0].grade is None
    assert result.education[0].grade_scale is None


def test_empty_profile_remains_existing_profile(student):
    result = to_eligibility_profile(
        student,
        ProfileData(),
    )

    assert result == Profile(
        student_id=str(student),
        education=[],
        skills=[],
        languages=[],
    )


def test_unrelated_profile_sections_are_not_eligibility_evidence(
    student,
):
    source = ProfileData(
        projects=[
            {
                "title": "Python project",
                "description": "English-language research.",
            }
        ],
        interests=["Python", "English"],
        preferences={
            "locations": ["United Kingdom"],
            "opportunity_types": ["research"],
        },
    )

    result = to_eligibility_profile(student, source)

    assert result.education == []
    assert result.skills == []
    assert result.languages == []


def test_adapter_does_not_mutate_source_profile(student):
    source = ProfileData(
        education=[EDUCATION],
        skills=["Python"],
    )

    original = source.model_dump()

    result = to_eligibility_profile(student, source)

    result.skills.append("SQL")
    result.education[0].field = "Changed"

    assert source.model_dump() == original


@pytest.mark.parametrize(
    "rule_type,threshold,expected_status",
    [
        (
            "degree_level",
            {"min": "bachelor_student"},
            Status.MET,
        ),
        (
            "degree_level",
            {"min": "master_student"},
            Status.NOT_MET,
        ),
        (
            "field_of_study",
            {"fields": ["Computer Engineering"]},
            Status.MET,
        ),
        (
            "skill",
            {"skill": "Python"},
            Status.MET,
        ),
        (
            "skill",
            {"skill": "Rust"},
            Status.NOT_MET,
        ),
        (
            "grade",
            {"min": 3.0, "scale": 4.0},
            Status.MET,
        ),
        (
            "grade",
            {"min": 3.8, "scale": 4.0},
            Status.NOT_MET,
        ),
        (
            "grade",
            {"min": 80, "scale": 100},
            Status.CANNOT_CHECK,
        ),
        (
            "language",
            {"code": "en", "min": "B2"},
            Status.CANNOT_CHECK,
        ),
    ],
)
def test_preserves_existing_eligibility_rule_semantics(
    student,
    rule_type,
    threshold,
    expected_status,
):
    source = ProfileData(
        education=[EDUCATION],
        skills=["Python"],
    )

    profile = to_eligibility_profile(student, source)

    requirement = Requirement(
        id="requirement-1",
        rule_type=rule_type,
        threshold=threshold,
    )

    assert check(requirement, profile).status is expected_status


@pytest.mark.parametrize(
    "rule_type,threshold",
    [
        ("degree_level", {"min": "bachelor_student"}),
        ("field_of_study", {"fields": ["Computer Engineering"]}),
        ("skill", {"skill": "Python"}),
        ("grade", {"min": 3.0, "scale": 4.0}),
        ("language", {"code": "en", "min": "B2"}),
    ],
)
def test_missing_data_is_not_negative_evidence(
    student,
    rule_type,
    threshold,
):
    profile = to_eligibility_profile(
        student,
        ProfileData(),
    )

    requirement = Requirement(
        id="requirement-1",
        rule_type=rule_type,
        threshold=threshold,
    )

    result = check(requirement, profile)

    assert result.status is Status.CANNOT_CHECK
    assert result.reason == "missing_profile_data"


@pytest.mark.parametrize("string_id", [False, True])
async def test_reader_accepts_both_consumer_identity_types(
    reader,
    repository,
    student,
    string_id,
):
    repository.get.return_value = ProfileData(
        skills=["Python"],
    )

    identity = str(student) if string_id else student

    result = await reader.profile(identity)

    assert result is not None
    assert result.student_id == str(student)
    assert result.skills == ["Python"]

    repository.get.assert_awaited_once_with(student)
    repository.lock_student.assert_not_awaited()
    repository.save.assert_not_awaited()


async def test_reader_preserves_missing_profile(
    reader,
    repository,
    student,
):
    repository.get.return_value = None

    assert await reader.profile(student) is None

    repository.save.assert_not_awaited()


async def test_reader_preserves_existing_empty_profile(
    reader,
    repository,
    student,
):
    repository.get.return_value = ProfileData()

    result = await reader.profile(student)

    assert result is not None
    assert result.student_id == str(student)
    assert result.education == []
    assert result.skills == []
    assert result.languages == []


async def test_reader_rejects_invalid_uuid(
    reader,
    repository,
):
    with pytest.raises(ValueError):
        await reader.profile("invalid-uuid")

    repository.get.assert_not_awaited()


async def test_reader_propagates_storage_failure(
    reader,
    repository,
    student,
):
    repository.get.side_effect = RuntimeError("Storage unavailable")

    with pytest.raises(RuntimeError, match="Storage unavailable"):
        await reader.profile(student)


def test_maps_languages_so_language_requirements_can_be_checked(student):
    source = ProfileData(languages=[{"code": "en", "level": "B2"}])

    result = to_eligibility_profile(student, source)

    assert [(entry.code, entry.level) for entry in result.languages] == [("en", "B2")]
    english = Requirement(id="r", rule_type="language", threshold={"code": "en", "min": "B2"})
    fluent = Requirement(id="r", rule_type="language", threshold={"code": "en", "min": "C1"})
    german = Requirement(id="r", rule_type="language", threshold={"code": "de", "min": "A1"})
    assert check(english, result).status == Status.MET
    assert check(fluent, result).status == Status.NOT_MET
    assert check(german, result).status == Status.NOT_MET


def test_without_languages_a_language_requirement_cannot_be_checked(student):
    result = to_eligibility_profile(student, ProfileData(skills=["Python"]))
    english = Requirement(id="r", rule_type="language", threshold={"code": "en", "min": "B2"})

    assert check(english, result).status == Status.CANNOT_CHECK
