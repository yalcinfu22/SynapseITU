"""Where applications are stored (ADR-0003).

``SqlApplicationRepository`` (``db_repository.py``) is the PostgreSQL version; it shares the
``Database`` transaction with the other modules, so a status change, its history row and the
membership of an accepted student are saved together (data contract of WBS-14.7).
``InMemoryApplicationRepository`` is for tests only.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from typing import Protocol
from uuid import UUID

from app.applications.models import Application, ApplicationEvent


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
