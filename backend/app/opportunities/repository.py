"""Where opportunities are stored (ADR-0003).

``OpportunityRepository`` is the interface the service uses. ``SqlOpportunityRepository``
(``db_repository.py``) is the PostgreSQL version that the running app uses.
``InMemoryOpportunityRepository`` is for tests only (Design Spec, Section 2, R3).

Every service method runs inside ``transaction()``: everything it reads and writes is one
database transaction, so a change is saved whole or not at all. Other modules that react to a
change in the same transaction (WBS-9.1 creates the board when an opportunity is published)
run inside it too.
"""

from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from dataclasses import replace
from typing import Protocol
from uuid import UUID

from app.opportunities.models import Institution, Opportunity


class OpportunityRepository(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]:
        """One unit of work. A transaction inside a transaction joins the outer one."""
        ...

    async def add(self, opportunity: Opportunity) -> None: ...

    async def get(self, opportunity_id: UUID, *, for_update: bool = False) -> Opportunity | None:
        """``for_update`` locks the record until the transaction ends, so two changes to the
        same opportunity run one after the other."""
        ...

    async def update(self, opportunity: Opportunity) -> None:
        """Save every field, and replace the requirements with ``opportunity.requirements``."""
        ...

    async def list_by_owner(self, owner_id: UUID) -> list[Opportunity]:
        """Newest first."""
        ...

    async def list_open(self) -> list[Opportunity]:
        """Every open opportunity with its requirements, newest first. A deadline may have
        passed; ``Opportunity.accepts_applications`` decides that."""
        ...

    async def institution_exists(self, institution_id: UUID) -> bool: ...

    async def list_institutions(self) -> list[Institution]:
        """Every institution, by name: what the owner chooses from in the form (FR-25)."""
        ...

    async def get_institution(
        self, institution_id: UUID, *, for_update: bool = False
    ) -> Institution | None: ...

    async def save_institution(self, institution: Institution) -> None:
        """Save the type, city, website and description (the name stays)."""
        ...

    async def account_institution(self, user_id: UUID) -> UUID | None:
        """The institution whose e-mail domain verified this account, if any."""
        ...


class InMemoryOpportunityRepository:
    """For tests. Keeps copies, so a caller that changes a returned object does not change
    the store."""

    def __init__(
        self,
        institutions: Iterable[UUID] | Mapping[UUID, str] = (),
        accounts: Mapping[UUID, UUID] | None = None,
    ) -> None:
        """``institutions``: ids, or ids with their names. ``accounts``: user id to the
        institution that verified the account."""
        names = dict(institutions) if isinstance(institutions, Mapping) else {}
        self._institutions = {i: Institution(i, names.get(i, str(i))) for i in institutions}
        self._accounts = dict(accounts or {})
        self._items: dict[UUID, Opportunity] = {}

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        yield

    async def add(self, opportunity: Opportunity) -> None:
        self._items[opportunity.id] = deepcopy(opportunity)

    async def get(self, opportunity_id: UUID, *, for_update: bool = False) -> Opportunity | None:
        found = self._items.get(opportunity_id)
        return deepcopy(found) if found else None

    async def update(self, opportunity: Opportunity) -> None:
        self._items[opportunity.id] = deepcopy(opportunity)

    async def list_by_owner(self, owner_id: UUID) -> list[Opportunity]:
        mine = [deepcopy(o) for o in self._items.values() if o.owner_id == owner_id]
        return sorted(mine, key=lambda o: o.created_at, reverse=True)

    async def list_open(self) -> list[Opportunity]:
        open_ = [deepcopy(o) for o in self._items.values() if o.status == "open"]
        return sorted(open_, key=lambda o: o.created_at, reverse=True)

    async def institution_exists(self, institution_id: UUID) -> bool:
        return institution_id in self._institutions

    async def list_institutions(self) -> list[Institution]:
        found = list(self._institutions.values())
        return sorted(found, key=lambda i: (i.name.casefold(), str(i.id)))

    async def get_institution(
        self, institution_id: UUID, *, for_update: bool = False
    ) -> Institution | None:
        return self._institutions.get(institution_id)

    async def save_institution(self, institution: Institution) -> None:
        old = self._institutions[institution.id]
        self._institutions[institution.id] = replace(institution, name=old.name)

    async def account_institution(self, user_id: UUID) -> UUID | None:
        return self._accounts.get(user_id)
