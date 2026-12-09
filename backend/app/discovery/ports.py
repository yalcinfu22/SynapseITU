"""Independent Discovery data interfaces (WBS-8.3, NFR-07, NFR-27)."""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.discovery.models import DiscoveryItem, PublicText

CandidateStatus = Literal[
    "draft",
    "open",
    "closed",
    "archived",
]


class DiscoverySummary(BaseModel):
    """Structured search terms from a ready CV summary.

    Original CV text and student identity are deliberately excluded.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )

    skills: tuple[PublicText, ...]
    interests: tuple[PublicText, ...]


class OpportunityCandidate(BaseModel):
    """Opportunity information required for independent matching.

    Publication history is required so that a candidate's status
    alone cannot establish public visibility.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )

    opportunity_id: UUID
    title: PublicText
    institution: PublicText
    description: str
    status: CandidateStatus
    published_at: datetime | None
    deadline: datetime | None = None

    @property
    def is_visible(self) -> bool:
        """Only previously published, non-draft records are discoverable."""
        return self.published_at is not None and self.status != "draft"

    def to_item(self) -> DiscoveryItem:
        """Project a visible candidate onto the public response contract."""
        if self.published_at is None or self.status == "draft":
            raise ValueError("Nonpublic opportunities cannot appear in discovery results.")

        return DiscoveryItem(
            opportunity_id=self.opportunity_id,
            title=self.title,
            institution=self.institution,
            status=self.status,
            deadline=self.deadline,
        )


class CvSummaries(Protocol):
    """Read minimized terms from the student's current ready CV summary."""

    async def ready(
        self,
        student_id: str,
    ) -> DiscoverySummary | None:
        """Return a ready summary, or None when unavailable."""
        ...


class ProfileInterests(Protocol):
    """Read the interests stored in the student's profile."""

    async def interests(
        self,
        student_id: str,
    ) -> tuple[str, ...]:
        """Return stored interests, or an empty tuple."""
        ...


class Opportunities(Protocol):
    """Read candidates through the opportunity owner's interface."""

    async def list_candidates(
        self,
    ) -> Sequence[OpportunityCandidate]:
        """Return published candidates independently of eligibility.

        Discovery also checks publication visibility defensively
        before using any candidate for matching.
        """
        ...


class FeatureSwitch(Protocol):
    """Read the administration-controlled feature availability."""

    async def is_on(
        self,
        feature: str,
    ) -> bool:
        """Return whether the requested feature is enabled."""
        ...
