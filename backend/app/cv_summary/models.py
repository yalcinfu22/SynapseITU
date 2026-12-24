"""Data models for CV summary generation (FR-21)."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.catalogue import ENTRIES

MAX_HIGHLIGHT_CHARS = 600
MAX_INFERRED_INTERESTS = 4
MAX_STORED_INTERESTS = 8  # the bound of the table: a stored summary can have more
# The interest entries of the catalogue. An inferred interest is one of these names.
INTEREST_NAMES: tuple[str, ...] = tuple(sorted(t.name for t in ENTRIES if "interest" in t.kinds))


class CvSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    skills: list[str]
    interests: list[str]
    # The local model writes these two from the CV text. They are kept only after the checks
    # of ``app.profiles.cv_summary_matching``. A summary that was stored before has neither.
    highlights: str | None = Field(default=None, max_length=MAX_HIGHLIGHT_CHARS)
    inferred_interests: list[str] = Field(default_factory=list, max_length=MAX_STORED_INTERESTS)


class InterestAnswer(BaseModel):
    """One interest in the answer of the model: an entry name and a quote from the CV."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: Literal[INTEREST_NAMES]  # type: ignore[valid-type]
    evidence: str = Field(max_length=400)


class MatchingAnswer(BaseModel):
    """The answer of the model before the checks. The bounds are wide: the checks cut."""

    model_config = ConfigDict(extra="forbid", strict=True)

    highlights: str = Field(max_length=2000)
    interests: list[InterestAnswer] = Field(max_length=24)


class CvSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "pending", "unsupported", "exhausted"]
    summary: CvSummary | None = None

    @model_validator(mode="after")
    def check_state(self) -> Self:
        if (self.status == "ready") != (self.summary is not None):
            raise ValueError("ready requires a summary; other states require no summary")
        return self
