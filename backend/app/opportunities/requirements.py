"""The requirement vocabulary and the threshold shape of each rule type.

The rule types and threshold shapes are those of the data contract (WBS-14.7) and of the
eligibility rules (WBS-7.1, ``app/eligibility/rules.py`` in PR #47). The names match that
module, so either module can import the other's constants once both are merged.
"""

from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

RuleType = Literal["degree_level", "field_of_study", "skill", "language", "grade"]
RULE_TYPES: tuple[str, ...] = get_args(RuleType)

# Ordered: a higher level meets a lower minimum.
DegreeLevel = Literal[
    "bachelor_student", "bachelor", "master_student", "master", "phd_student", "phd"
]
DEGREE_LEVELS: list[str] = list(get_args(DegreeLevel))
CefrLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]
CEFR_LEVELS: list[str] = list(get_args(CefrLevel))

Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
LanguageCode = Annotated[  # ISO 639-1, for example "tr" or "en"
    # The pattern is checked before lowercasing, so it accepts both cases.
    str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z]{2}$")
]


class _Threshold(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DegreeLevelThreshold(_Threshold):
    min: DegreeLevel


class FieldOfStudyThreshold(_Threshold):
    fields: list[Term] = Field(min_length=1, max_length=20)


class SkillThreshold(_Threshold):
    skill: Term


class LanguageThreshold(_Threshold):
    code: LanguageCode
    min: CefrLevel


class GradeThreshold(_Threshold):
    min: float = Field(ge=0, allow_inf_nan=False)
    scale: float = Field(gt=0, le=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def _min_within_scale(self):
        if self.min > self.scale:
            raise ValueError("min must not be greater than scale")
        return self


THRESHOLDS: dict[str, type[_Threshold]] = {
    "degree_level": DegreeLevelThreshold,
    "field_of_study": FieldOfStudyThreshold,
    "skill": SkillThreshold,
    "language": LanguageThreshold,
    "grade": GradeThreshold,
}


def validate_threshold(rule_type: str, threshold: dict[str, Any]) -> dict[str, Any]:
    """Return the normalized threshold, or raise one ``invalid_threshold`` error.

    The error belongs to the whole threshold field, so the form shows it next to the
    requirement; its message names the wrong part, for example ``min: ...``.
    """
    try:
        return THRESHOLDS[rule_type].model_validate(threshold).model_dump()
    except ValidationError as exc:
        detail = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'threshold'}: "
            f"{e['msg'].removeprefix('Value error, ')}"
            for e in exc.errors()
        )
        raise PydanticCustomError("invalid_threshold", "{detail}", {"detail": detail}) from None
