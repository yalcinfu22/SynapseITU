"""Where opportunities are stored (ADR-0003).

``OpportunityRepository`` is the interface the service uses. ``InMemoryOpportunityRepository``
is for unit tests and for running the API before the database version exists. The database
version (SQLAlchemy, tables of migrations 001 and 002) follows when WBS-14.3 is merged.
"""

from collections.abc import Iterable
from copy import deepcopy
from typing import Protocol
from uuid import UUID

from app.opportunities.models import Opportunity


class OpportunityRepository(Protocol):
    async def add(self, opportunity: Opportunity) -> None: ...

    async def get(self, opportunity_id: UUID) -> Opportunity | None: ...

    async def update(self, opportunity: Opportunity) -> None:
        """Save every field, and replace the requirements with ``opportunity.requirements``."""
        ...

    async def list_by_owner(self, owner_id: UUID) -> list[Opportunity]:
        """Newest first."""
        ...

    async def institution_exists(self, institution_id: UUID) -> bool: ...


class InMemoryOpportunityRepository:
    """Keeps copies, so a caller that changes a returned object does not change the store."""

    def __init__(self, institutions: Iterable[UUID] = ()) -> None:
        self._institutions = set(institutions)
        self._items: dict[UUID, Opportunity] = {}

    async def add(self, opportunity: Opportunity) -> None:
        self._items[opportunity.id] = deepcopy(opportunity)

    async def get(self, opportunity_id: UUID) -> Opportunity | None:
        found = self._items.get(opportunity_id)
        return deepcopy(found) if found else None

    async def update(self, opportunity: Opportunity) -> None:
        self._items[opportunity.id] = deepcopy(opportunity)

    async def list_by_owner(self, owner_id: UUID) -> list[Opportunity]:
        mine = [deepcopy(o) for o in self._items.values() if o.owner_id == owner_id]
        return sorted(mine, key=lambda o: o.created_at, reverse=True)

    async def institution_exists(self, institution_id: UUID) -> bool:
        return institution_id in self._institutions
