"""The data that the chatbot tools read (D-10.3-05).

The opportunities come from WBS-5.1 and the university records from WBS-13.2. Their owners
give the adapters; until then, the fakes are in tests/ only.
"""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from app.eligibility.models import Opportunity

Kind = Literal["program", "lab", "position"]
Relation = Literal["position_lab", "position_program"]


class UniversityRecord(BaseModel):
    """A program, lab or position of the data agent, with the fields of 14.7 only."""

    model_config = ConfigDict(frozen=True)

    id: str
    kind: Kind
    name: str
    description: str
    institution: str | None = None
    source_url: str  # the page at the university
    details: dict[str, Any] = {}  # the type-validated payload; the tools pass an allow-list only


class RecordLink(BaseModel):
    """A forward link: from a position to its lab or to its program."""

    model_config = ConfigDict(frozen=True)

    relation: Relation
    record: UniversityRecord


class Opportunities(Protocol):
    """The same method names as the 7.1 Store, so one adapter serves 7.1, 8.2 and 10.3."""

    async def open_opportunities(self) -> list[Opportunity]: ...

    async def opportunity(self, opportunity_id: str) -> Opportunity | None: ...  # open only


class UniversityRecords(Protocol):
    """Active records only: the records that the data agent archived are not in the result."""

    async def active(self, kind: Kind | None = None) -> list[UniversityRecord]: ...

    async def get(self, record_id: str) -> UniversityRecord | None: ...

    async def links(self, record_id: str) -> list[RecordLink]: ...
