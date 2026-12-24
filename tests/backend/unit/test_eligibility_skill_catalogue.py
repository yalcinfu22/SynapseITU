"""The skill rule with the catalogue (WBS-7.1; FR-36): two spellings of one entry are one skill.

The word rule of today stays until the texts of the database are mapped to entries, only so
that no pair that is met today becomes not met.
"""

import pytest

from app.eligibility.models import Profile, Requirement
from app.eligibility.rules import Status, check


def result(need: str, *have: str):
    requirement = Requirement(id="r1", rule_type="skill", threshold={"skill": need})
    return check(requirement, Profile(student_id="s1", skills=list(have)))


@pytest.mark.parametrize(
    "need, have",
    [
        ("React.js", "React"),
        ("JS", "JavaScript"),
        ("Postgres", "PostgreSQL"),
        ("Machine learning", "Makine öğrenmesi"),
    ],
)
def test_two_spellings_of_one_entry_are_met(need, have):
    assert result(need, "Welding", have).status is Status.MET


@pytest.mark.parametrize(
    "need, have",
    [
        ("Java", "JavaScript"),
        ("C", "C++"),
        ("SQL", "PostgreSQL"),
        ("Machine learning", "ML engineer"),  # an alias is a whole spelling, not a word
    ],
)
def test_another_entry_or_a_free_text_is_not_met(need, have):
    found = result(need, have)
    assert found.status is Status.NOT_MET
    assert found.reason == "skill_missing"


@pytest.mark.parametrize(
    "need, have",
    [
        ("React", "React Native developer"),
        ("Underwater basket weaving", "underwater basket weaving"),
    ],
)
def test_a_pair_that_the_word_rule_meets_today_stays_met(need, have):
    assert result(need, have).status is Status.MET


def test_a_profile_with_no_skill_cannot_be_checked():
    found = result("React.js")
    assert found.status is Status.CANNOT_CHECK
    assert found.reason == "missing_profile_data"
