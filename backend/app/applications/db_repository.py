"""PostgreSQL storage of applications (ADR-0003; tables of migration 005)."""

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    Table,
    Text,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.applications.models import Application, ApplicationEvent, InterestRequest, Member
from app.applications.repository import ConcurrentChange
from app.db import Database

metadata = MetaData()

applications = Table(
    "applications",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("opportunity_id", PgUUID(as_uuid=True), nullable=False),
    Column("student_id", PgUUID(as_uuid=True), nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

application_events = Table(
    "application_events",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("seq", BigInteger),  # set by PostgreSQL: the order of the changes
    Column("application_id", PgUUID(as_uuid=True), nullable=False),
    Column("actor_id", PgUUID(as_uuid=True)),
    Column("previous_status", Text),
    Column("new_status", Text, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
)


interest_requests = Table(
    "interest_requests",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("opportunity_id", PgUUID(as_uuid=True), nullable=False),
    Column("student_id", PgUUID(as_uuid=True), nullable=False),
    Column("owner_id", PgUUID(as_uuid=True), nullable=False),
    Column("initiator", Text, nullable=False),
    Column("message", Text),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("decided_at", DateTime(timezone=True)),
)

_ATTEMPTS = 3

_INTEREST_FIELDS = (
    "id",
    "opportunity_id",
    "student_id",
    "owner_id",
    "initiator",
    "message",
    "status",
    "created_at",
    "updated_at",
    "decided_at",
)


class SqlPeople:
    """Names from ``users`` and current members from ``memberships`` (FR-50), in the
    transaction of the caller. Only the name leaves: never an e-mail address."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def names(self, user_ids: list[UUID]) -> dict[UUID, str]:
        if not user_ids:
            return {}
        rows = await self._database.session().execute(
            text("SELECT id, name FROM users WHERE id = ANY(:ids)"), {"ids": list(user_ids)}
        )
        return {row.id: row.name for row in rows}

    async def members(self, opportunity_id: UUID, today: date) -> list[Member]:
        rows = await self._database.session().execute(
            text("""
                SELECT u.id, u.name, min(m.start_date) AS since
                FROM memberships m JOIN users u ON u.id = m.user_id
                WHERE m.opportunity_id = :opportunity AND m.start_date <= :today
                  AND (m.end_date IS NULL OR m.end_date >= :today)
                GROUP BY u.id, u.name
                ORDER BY since, u.name, u.id
            """),
            {"opportunity": opportunity_id, "today": today},
        )
        return [Member(row.id, row.name, row.since) for row in rows]


class SqlContacts:
    """Name and e-mail address of the two people of interest requests (FR-33). The service
    shows the address only once a request is accepted."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def contacts(self, user_ids: list[UUID]) -> dict[UUID, tuple[str, str]]:
        if not user_ids:
            return {}
        rows = await self._database.session().execute(
            text("SELECT id, name, email FROM users WHERE id = ANY(:ids)"),
            {"ids": list(user_ids)},
        )
        return {row.id: (row.name, row.email) for row in rows}


class SqlApplicationRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._database.transaction()

    async def add_if_absent(self, application: Application) -> tuple[Application, bool]:
        # The unique (opportunity_id, student_id) constraint of migration 005 decides: when
        # two requests arrive at once, one inserts and the other gets the existing row.
        inserted = await self._database.session().scalar(
            pg_insert(applications)
            .values(**_row(application))
            .on_conflict_do_nothing(index_elements=["opportunity_id", "student_id"])
            .returning(applications.c.id)
        )
        if inserted is not None:
            return application, True
        existing = await self.find(application.opportunity_id, application.student_id)
        assert existing is not None
        return existing, False

    async def get(self, application_id: UUID, *, for_update: bool = False) -> Application | None:
        query = select(applications).where(applications.c.id == application_id)
        if for_update:
            query = query.with_for_update()
        return await self._one(query)

    async def find(self, opportunity_id: UUID, student_id: UUID) -> Application | None:
        return await self._one(
            select(applications).where(
                applications.c.opportunity_id == opportunity_id,
                applications.c.student_id == student_id,
            )
        )

    async def update(self, application: Application) -> None:
        await self._database.session().execute(
            update(applications)
            .where(applications.c.id == application.id)
            .values(status=application.status, updated_at=application.updated_at)
        )

    async def add_event(self, event: ApplicationEvent) -> None:
        await self._database.session().execute(
            insert(application_events).values(
                id=event.id,
                application_id=event.application_id,
                actor_id=event.actor_id,
                previous_status=event.previous_status,
                new_status=event.new_status,
                occurred_at=event.occurred_at,
            )
        )

    async def history(self, application_ids: Sequence[UUID]) -> dict[UUID, list[ApplicationEvent]]:
        result: dict[UUID, list[ApplicationEvent]] = {i: [] for i in application_ids}
        if not application_ids:
            return result
        columns = [c for c in application_events.c if c.name != "seq"]
        rows = await self._database.session().execute(
            select(*columns)
            .where(application_events.c.application_id.in_(application_ids))
            .order_by(application_events.c.seq)
        )
        for row in rows.mappings():
            result[row["application_id"]].append(ApplicationEvent(**row))
        return result

    async def list_by_student(self, student_id: UUID) -> list[Application]:
        return await self._many(
            select(applications)
            .where(applications.c.student_id == student_id)
            .order_by(applications.c.created_at.desc(), applications.c.id.desc())
        )

    async def list_by_opportunity(self, opportunity_id: UUID) -> list[Application]:
        return await self._many(
            select(applications)
            .where(applications.c.opportunity_id == opportunity_id)
            .order_by(applications.c.created_at.desc(), applications.c.id.desc())
        )

    async def _one(self, query: Any) -> Application | None:
        row = (await self._database.session().execute(query)).mappings().first()
        return Application(**row) if row else None

    async def _many(self, query: Any) -> list[Application]:
        rows = (await self._database.session().execute(query)).mappings().all()
        return [Application(**row) for row in rows]


def _row(application: Application) -> dict[str, Any]:
    return {
        "id": application.id,
        "opportunity_id": application.opportunity_id,
        "student_id": application.student_id,
        "status": application.status,
        "created_at": application.created_at,
        "updated_at": application.updated_at,
    }


class SqlInterestRequestRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._database.transaction()

    async def add_if_no_pending(self, request: InterestRequest) -> tuple[InterestRequest, bool]:
        # The partial unique index of migration 006 allows one pending request per
        # opportunity, student and owner: when two arrive at once, one is saved.
        values = {name: getattr(request, name) for name in _INTEREST_FIELDS}
        statement = (
            pg_insert(interest_requests)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=["opportunity_id", "student_id", "owner_id"],
                index_where=interest_requests.c.status == "pending",
            )
            .returning(interest_requests.c.id)
        )
        # Not inserted means a pending request existed when PostgreSQL checked the index. It
        # may be answered before the lookup that follows (each statement has its own snapshot
        # under READ COMMITTED): then there is no pending request any more, and the next
        # attempt inserts this one (review of #74).
        for _ in range(_ATTEMPTS):
            try:
                inserted = await self._database.session().scalar(statement)
            except IntegrityError as error:
                if "interest_requests_student_id_fkey" in str(error.orig):
                    raise LookupError("no such student") from error
                raise
            if inserted is not None:
                return request, True
            existing = await self.find_pending(
                request.opportunity_id, request.student_id, request.owner_id
            )
            if existing is not None:
                return existing, False
        raise ConcurrentChange("the pending request kept changing; try again")

    async def get(self, request_id: UUID, *, for_update: bool = False) -> InterestRequest | None:
        query = select(interest_requests).where(interest_requests.c.id == request_id)
        if for_update:
            query = query.with_for_update()
        row = (await self._database.session().execute(query)).mappings().first()
        return InterestRequest(**row) if row else None

    async def find_pending(
        self, opportunity_id: UUID, student_id: UUID, owner_id: UUID
    ) -> InterestRequest | None:
        query = select(interest_requests).where(
            interest_requests.c.opportunity_id == opportunity_id,
            interest_requests.c.student_id == student_id,
            interest_requests.c.owner_id == owner_id,
            interest_requests.c.status == "pending",
        )
        row = (await self._database.session().execute(query)).mappings().first()
        return InterestRequest(**row) if row else None

    async def update(self, request: InterestRequest) -> None:
        await self._database.session().execute(
            update(interest_requests)
            .where(interest_requests.c.id == request.id)
            .values(
                status=request.status,
                updated_at=request.updated_at,
                decided_at=request.decided_at,
            )
        )

    async def list_for(self, user_id: UUID) -> list[InterestRequest]:
        query = (
            select(interest_requests)
            .where(
                (interest_requests.c.student_id == user_id)
                | (interest_requests.c.owner_id == user_id)
            )
            .order_by(interest_requests.c.created_at.desc(), interest_requests.c.id.desc())
        )
        rows = (await self._database.session().execute(query)).mappings().all()
        return [InterestRequest(**row) for row in rows]
