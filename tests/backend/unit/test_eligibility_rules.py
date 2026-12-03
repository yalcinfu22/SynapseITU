"""WBS-7.1 DoD: each rule type of the data contract (WBS-14.7) has a rule test."""

import logging

import pytest

from app.eligibility.models import Education, Language, Profile, Requirement, RuleType
from app.eligibility.rules import RULES, Status, check

PROFILE = Profile(
    student_id="s1",
    education=[
        Education(
            degree_level="bachelor_student",
            field="Bilgisayar Mühendisliği",
            grade=3.1,
            grade_scale=4.0,
        )
    ],
    skills=["Python", "PyTorch", "CPU design", "Machine learning (PyTorch)"],
    languages=[Language(code="en", level="B2")],
)
EMPTY = Profile(student_id="s2")


def req(rule_type: RuleType, **threshold) -> Requirement:
    return Requirement(id="r1", rule_type=rule_type, threshold=threshold)


# (requirement, expected status, expected reason; None = any reason)
CASES = [
    (req("degree_level", min="bachelor_student"), Status.MET, None),
    (req("degree_level", min="master"), Status.NOT_MET, None),
    (req("field_of_study", fields=["bilgisayar muhendisligi"]), Status.MET, None),
    # Word order does not matter, but a part of the name is not enough for a field.
    (req("field_of_study", fields=["Mühendisliği Bilgisayar"]), Status.MET, None),
    (req("field_of_study", fields=["Bilgisayar"]), Status.NOT_MET, None),
    (req("field_of_study", fields=["Electrical Engineering"]), Status.NOT_MET, None),
    (req("skill", skill="pytorch"), Status.MET, None),
    # All words of the required skill are in one skill of the student, in any order.
    (req("skill", skill="design a CPU"), Status.MET, None),
    (req("skill", skill="machine learning"), Status.MET, None),
    (req("skill", skill="deep learning"), Status.NOT_MET, None),
    (req("skill", skill="ROS 2"), Status.NOT_MET, None),
    (req("language", code="en", min="B2"), Status.MET, None),
    (req("language", code="EN", min="B2"), Status.MET, None),
    (req("language", code="en", min="C1"), Status.NOT_MET, "language_too_low"),
    (req("language", code="de", min="A1"), Status.NOT_MET, "language_missing"),
    (req("grade", min=3.0, scale=4.0), Status.MET, None),
    (req("grade", min=3.5, scale=4.0), Status.NOT_MET, None),
]


def test_each_rule_type_has_a_rule_and_a_test():
    rule_types = set(RuleType.__args__)
    assert set(RULES) == rule_types
    assert {r.rule_type for r, _, _ in CASES} == rule_types


@pytest.mark.parametrize(("requirement", "expected", "reason"), CASES)
def test_rule_against_a_full_profile(requirement, expected, reason):
    result = check(requirement, PROFILE)
    assert result.status is expected
    assert (result.reason is None) == (expected is Status.MET)
    if reason:
        assert result.reason == reason


@pytest.mark.parametrize("rule_type", RuleType.__args__)
def test_missing_profile_data_cannot_be_checked(rule_type):
    requirement = next(r for r, _, _ in CASES if r.rule_type == rule_type)
    result = check(requirement, EMPTY)
    assert result.status is Status.CANNOT_CHECK
    assert result.reason == "missing_profile_data"


def test_grade_on_another_scale_cannot_be_checked():
    result = check(req("grade", min=75, scale=100), PROFILE)
    assert result.status is Status.CANNOT_CHECK


def test_bad_levels_and_bad_thresholds_never_crash(caplog):
    """One bad profile entry or one bad requirement must not break the search (review of #47)."""

    def outcome(requirement: Requirement, **profile) -> tuple[Status, str | None]:
        result = check(requirement, Profile(student_id="student-7", **profile))
        return result.status, result.reason

    english_b2 = req("language", code="en", min="B2")

    def lang(code: str, level: str) -> dict:
        return {"languages": [Language(code=code, level=level)]}

    # Profile levels are read in their canonical form: upper case for a language level.
    assert outcome(english_b2, **lang(" EN ", " b2 ")) == (Status.MET, None)
    # The three language cases that look alike:
    assert outcome(english_b2) == (Status.CANNOT_CHECK, "missing_profile_data")
    assert outcome(english_b2, **lang("de", "C1")) == (Status.NOT_MET, "language_missing")
    assert outcome(english_b2, **lang("en", "native")) == (
        Status.CANNOT_CHECK,
        "missing_profile_data",
    )
    # One usable entry is enough when another entry of the same language is not usable.
    both = {"languages": [Language(code="en", level="native"), Language(code="en", level="c1")]}
    assert outcome(english_b2, **both) == (Status.MET, None)
    # Degree levels are lower case; an unknown one is not usable data.
    bachelor = req("degree_level", min="bachelor")
    assert outcome(bachelor, education=[Education(degree_level=" Master ")]) == (Status.MET, None)
    assert outcome(bachelor, education=[Education(degree_level="doctor")]) == (
        Status.CANNOT_CHECK,
        "missing_profile_data",
    )

    # A bad requirement: cannot be checked, with its own reason and one warning in the log.
    full = PROFILE.model_dump(exclude={"student_id"})
    bad_requirements = [
        req("language", code="en", min="X9"),
        req("degree_level", min="doctor"),
        req("skill"),
        req("grade", min=3.0),
    ]
    for bad in bad_requirements:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.eligibility.rules"):
            assert outcome(bad, **full) == (Status.CANNOT_CHECK, "invalid_requirement"), bad
        [record] = [r for r in caplog.records if r.name == "app.eligibility.rules"]
        message = record.getMessage()
        assert record.levelno == logging.WARNING
        assert "r1" in message and bad.rule_type in message
        # No profile data and no threshold value in the log (NFR-19).
        assert "student-7" not in message and "Python" not in message and "X9" not in message
