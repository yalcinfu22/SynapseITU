"""PostgreSQL storage of applications (ADR-0003; tables of migration 005)."""

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Column, DateTime, MetaData, Table, Text, insert, select, update
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.applications.models import Application, ApplicationEvent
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
