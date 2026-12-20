"""Data models for CV summary generation (FR-21)."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator


class CvSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    skills: list[str]
    interests: list[str]


class CvSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "pending", "unsupported", "exhausted"]
    summary: CvSummary | None = None

    @model_validator(mode="after")
    def check_state(self) -> Self:
        if (self.status == "ready") != (self.summary is not None):
            raise ValueError("ready requires a summary; other states require no summary")
        return self
