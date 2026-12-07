"""Structured requirements of an opportunity (WBS-5.1, FR-25, data contract of WBS-14.7)."""

import pytest
from pydantic import ValidationError

from app.opportunities.schemas import RequirementIn


def req(rule_type, threshold, **extra):
    return RequirementIn.model_validate({"rule_type": rule_type, "threshold": threshold, **extra})


@pytest.mark.parametrize(
    ("rule_type", "threshold", "stored"),
    [
        ("degree_level", {"min": "bachelor_student"}, {"min": "bachelor_student"}),
        (
            "field_of_study",
            {"fields": [" Computer Engineering ", "Electronics"]},
            {"fields": ["Computer Engineering", "Electronics"]},
        ),
        ("skill", {"skill": " PyTorch "}, {"skill": "PyTorch"}),
        ("language", {"code": "TR", "min": "C1"}, {"code": "tr", "min": "C1"}),
        ("grade", {"min": 3.0, "scale": 4.0}, {"min": 3.0, "scale": 4.0}),
    ],
)
def test_each_rule_type_accepts_its_threshold_and_stores_it_normalized(
    rule_type, threshold, stored
):
    r = req(rule_type, threshold)
    assert r.rule_type == rule_type
    assert r.threshold == stored


def test_defaults_are_must_have_with_weight_one():
    r = req("skill", {"skill": "SQL"})
    assert r.must_have is True
    assert r.weight == 1.0


def test_a_plus_requirement_keeps_its_flag_and_weight():
    r = req("skill", {"skill": "Docker"}, must_have=False, weight=2.5)
    assert r.must_have is False
    assert r.weight == 2.5


def test_unknown_rule_type_is_rejected():
    """Data contract: reject unrecognized rule types on publication."""
    with pytest.raises(ValidationError) as exc:
        req("age", {"min": 18})
    assert exc.value.errors()[0]["loc"] == ("rule_type",)


@pytest.mark.parametrize(
    ("rule_type", "threshold"),
    [
        ("degree_level", {"min": "high_school"}),
        ("degree_level", {}),
        ("field_of_study", {"fields": []}),
        ("field_of_study", {"fields": ["  "]}),
        ("skill", {"skill": ""}),
        ("skill", {"skill": "SQL", "level": "expert"}),  # unknown key
        ("language", {"code": "turkish", "min": "C1"}),
        ("language", {"code": "tr", "min": "native"}),
        ("grade", {"min": 5.0, "scale": 4.0}),
        ("grade", {"min": -1, "scale": 4.0}),
        ("grade", {"min": 3.0, "scale": 0}),
        ("grade", {"min": 3.0}),
    ],
)
def test_a_wrong_threshold_is_an_error_on_the_threshold_field(rule_type, threshold):
    with pytest.raises(ValidationError) as exc:
        req(rule_type, threshold)
    errors = exc.value.errors()
    assert [e["loc"] for e in errors] == [("threshold",)]
    assert errors[0]["type"] == "invalid_threshold"


def test_the_threshold_error_says_which_part_is_wrong():
    with pytest.raises(ValidationError) as exc:
        req("language", {"code": "tr", "min": "native"})
    assert exc.value.errors()[0]["msg"].startswith("min: ")


@pytest.mark.parametrize("weight", [-1, float("nan"), float("inf"), 101])
def test_weight_must_be_a_finite_number_from_0_to_100(weight):
    with pytest.raises(ValidationError) as exc:
        req("skill", {"skill": "SQL"}, weight=weight)
    assert exc.value.errors()[0]["loc"] == ("weight",)
