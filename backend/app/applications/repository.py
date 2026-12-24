"""Where applications are stored (ADR-0003).

``SqlApplicationRepository`` (``db_repository.py``) is the PostgreSQL version; it shares the
``Database`` transaction with the other modules, so a status change, its history row and the
membership of an accepted student are saved together (data contract of WBS-14.7).
``InMemoryApplicationRepository`` is for tests only.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from datetime import date
from typing import Protocol
from uuid import UUID

from app.applications.models import Application, ApplicationEvent, InterestRequest, Member


class ApplicationRepository(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def add_if_absent(self, application: Application) -> tuple[Application, bool]:
        """Save it unless the student already applied to the opportunity. Returns the stored
        application and whether it is new (two requests at once create one application)."""
        ...

    async def get(self, application_id: UUID, *, for_update: bool = False) -> Application | None:
        """``for_update`` locks the application until the transaction ends (WBS-14.7)."""
        ...

    async def find(self, opportunity_id: UUID, student_id: UUID) -> Application | None: ...

    async def update(self, application: Application) -> None: ...

    async def add_event(self, event: ApplicationEvent) -> None: ...

    async def history(self, application_ids: Sequence[UUID]) -> dict[UUID, list[ApplicationEvent]]:
        """Each application's status changes in the order they were recorded."""
        ...

    async def list_by_student(self, student_id: UUID) -> list[Application]:
        """Newest first."""
        ...

    async def list_by_opportunity(self, opportunity_id: UUID) -> list[Application]:
        """Newest first."""
        ...


class InMemoryApplicationRepository:
    """For tests. Keeps copies, as the database does."""

    def __init__(self) -> None:
        self._applications: dict[UUID, Application] = {}
        self._events: list[ApplicationEvent] = []

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        yield

    async def add_if_absent(self, application: Application) -> tuple[Application, bool]:
        existing = await self.find(application.opportunity_id, application.student_id)
        if existing is not None:
            return existing, False
        self._applications[application.id] = deepcopy(application)
        return deepcopy(application), True

    async def get(self, application_id: UUID, *, for_update: bool = False) -> Application | None:
        found = self._applications.get(application_id)
        return deepcopy(found) if found else None

    async def find(self, opportunity_id: UUID, student_id: UUID) -> Application | None:
        for a in self._applications.values():
            if (a.opportunity_id, a.student_id) == (opportunity_id, student_id):
                return deepcopy(a)
        return None

    async def update(self, application: Application) -> None:
        self._applications[application.id] = deepcopy(application)

    async def add_event(self, event: ApplicationEvent) -> None:
        self._events.append(deepcopy(event))

    async def history(self, application_ids: Sequence[UUID]) -> dict[UUID, list[ApplicationEvent]]:
        result: dict[UUID, list[ApplicationEvent]] = {i: [] for i in application_ids}
        for event in self._events:  # in the order they were recorded, as seq in SQL
            if event.application_id in result:
                result[event.application_id].append(deepcopy(event))
        return result

    async def list_by_student(self, student_id: UUID) -> list[Application]:
        return self._newest(a for a in self._applications.values() if a.student_id == student_id)

    async def list_by_opportunity(self, opportunity_id: UUID) -> list[Application]:
        return self._newest(
            a for a in self._applications.values() if a.opportunity_id == opportunity_id
        )

    @staticmethod
    def _newest(applications) -> list[Application]:
        return [
            deepcopy(a)
            for a in sorted(applications, key=lambda a: (a.created_at, a.id), reverse=True)
        ]


class InMemoryPeople:
    """For tests: names by account and (user, opportunity, start, end) memberships."""

    def __init__(self, names: dict[UUID, str] | None = None) -> None:
        self.known = dict(names or {})
        self.memberships: list[tuple[UUID, UUID, date, date | None]] = []

    async def names(self, user_ids: list[UUID]) -> dict[UUID, str]:
        return {i: self.known[i] for i in user_ids if i in self.known}

    async def members(self, opportunity_id: UUID, today: date) -> list[Member]:
        since: dict[UUID, date] = {}
        for user, opportunity, start, end in self.memberships:
            if opportunity == opportunity_id and start <= today and (end is None or end >= today):
                since[user] = min(start, since.get(user, start))
        return sorted(
            (Member(user, self.known.get(user, ""), start) for user, start in since.items()),
            key=lambda m: (m.since, m.name, m.user_id),
        )


class ConcurrentChange(Exception):
    """The record kept changing under concurrent requests; the caller may try again."""


class InterestRequestRepository(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def add_if_no_pending(self, request: InterestRequest) -> tuple[InterestRequest, bool]:
        """Save it unless the two already have a pending request for the opportunity (FR-33).
        Returns the stored request and whether it is new. Raises ``LookupError`` when the
        student does not exist, and ``ConcurrentChange`` in the rare case that the pending
        request keeps being answered while this one is sent."""
        ...

    async def get(
        self, request_id: UUID, *, for_update: bool = False
    ) -> InterestRequest | None: ...

    async def find_pending(
        self, opportunity_id: UUID, student_id: UUID, owner_id: UUID
    ) -> InterestRequest | None: ...

    async def update(self, request: InterestRequest) -> None: ...

    async def list_for(self, user_id: UUID) -> list[InterestRequest]:
        """Sent and received, newest first."""
        ...


class InMemoryInterestRequestRepository:
    """For tests. ``users`` are the IDs that exist; empty means every ID exists."""

    def __init__(self, users: Sequence[UUID] = ()) -> None:
        self._users = set(users)
        self._requests: dict[UUID, InterestRequest] = {}

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        yield

    async def add_if_no_pending(self, request: InterestRequest) -> tuple[InterestRequest, bool]:
        if self._users and request.student_id not in self._users:
            raise LookupError("no such student")
        existing = await self.find_pending(
            request.opportunity_id, request.student_id, request.owner_id
        )
        if existing is not None:
            return existing, False
        self._requests[request.id] = deepcopy(request)
        return deepcopy(request), True

    async def get(self, request_id: UUID, *, for_update: bool = False) -> InterestRequest | None:
        found = self._requests.get(request_id)
        return deepcopy(found) if found else None

    async def find_pending(
        self, opportunity_id: UUID, student_id: UUID, owner_id: UUID
    ) -> InterestRequest | None:
        for r in self._requests.values():
            trio = (r.opportunity_id, r.student_id, r.owner_id)
            if trio == (opportunity_id, student_id, owner_id) and r.status == "pending":
                return deepcopy(r)
        return None

    async def update(self, request: InterestRequest) -> None:
        self._requests[request.id] = deepcopy(request)

    async def list_for(self, user_id: UUID) -> list[InterestRequest]:
        mine = [r for r in self._requests.values() if user_id in (r.student_id, r.owner_id)]
        return [deepcopy(r) for r in sorted(mine, key=lambda r: (r.created_at, r.id), reverse=True)]
