"""The data that the candidate ranking reads (WBS-8.4; Design Spec 4.5.4).

The ports only read: the ranking never changes an application (NFR-25). Their adapters come
with the modules that own the data: opportunities (5.1), applications (6.1), CV summaries (4.2)
and the admin switches (2.2). Until then, the fakes are in tests/ only, and the endpoint
answers 503 ``not_configured`` (R3).
"""

from dataclasses import dataclass, field
from typing import Protocol

from app.eligibility.models import Requirement


@dataclass(frozen=True)
class OpportunityForRanking:
    id: str
    owner_id: str | None  # None: a retained record with no owner (WBS-14.7)
    title: str
    description: str
    requirements: list[Requirement] = field(default_factory=list)


@dataclass(frozen=True)
class Applicant:
    """An open application: submitted or under review."""

    application_id: str
    student_id: str


class OpportunityReader(Protocol):
    async def opportunity(self, opportunity_id: str) -> OpportunityForRanking | None: ...


class Applications(Protocol):
    async def open_applications(self, opportunity_id: str) -> list[Applicant]:
        """Oldest first, so equal scores keep the order of the applications."""
        ...


class CvSummaries(Protocol):
    async def text(self, student_id: str) -> str | None:
        """The ready CV summary as text, or None when there is none yet (UC-11 A1)."""
        ...


class FeatureSwitch(Protocol):
    async def is_on(self, feature: str) -> bool: ...
