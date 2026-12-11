"""Read active PostgreSQL catalogue records for the WBS-10.3 chatbot tools."""

import json
from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from app.university_import.records import RecordKind

RECORD_COLUMNS = """
record.id::text AS id, record.record_type AS kind, record.name, record.description,
record.source_url, institution.name AS institution, record.payload::text AS payload
"""
RECORD_TABLES = """
FROM university_records AS record
JOIN import_sources AS source ON source.id = record.source_id
JOIN institutions AS institution ON institution.id = source.institution_id
"""

ACTIVE_RECORDS = "WHERE record.archived_at IS NULL"

DETAIL_FIELDS = {
    "program": ("department", "degree_level"),
    "lab": ("research_areas",),
    "position": ("position_type", "status", "application_deadline"),
}


class CatalogueConnection(Protocol):
    async def fetch(self, query: str, *args): ...

    async def fetchrow(self, query: str, *args): ...


def _record_data(row) -> dict[str, Any]:
    record = dict(row)
    payload = json.loads(record.pop("payload"))
    record["details"] = {
        key: payload[key] for key in DETAIL_FIELDS[record["kind"]] if key in payload
    }
    return record


class PostgresUniversityRecords[RecordT, LinkT]:
    """Implements the chatbot port using its model validators and an asyncpg pool or connection."""

    def __init__(
        self,
        connection: CatalogueConnection,
        record_model: Callable[[dict[str, Any]], RecordT],
        link_model: Callable[[dict[str, Any]], LinkT],
    ) -> None:
        self.connection = connection
        self.record_model = record_model
        self.link_model = link_model

    async def active(self, kind: RecordKind | None = None) -> list[RecordT]:
        rows = await self.connection.fetch(
            f"""
            SELECT {RECORD_COLUMNS} {RECORD_TABLES}
            {ACTIVE_RECORDS} AND ($1::text IS NULL OR record.record_type = $1)
            ORDER BY record.name, record.id
            """,
            kind,
        )
        return [self.record_model(_record_data(row)) for row in rows]

    async def get(self, record_id: str) -> RecordT | None:
        try:
            record_uuid = UUID(record_id)
        except ValueError:
            return None
        row = await self.connection.fetchrow(
            f"SELECT {RECORD_COLUMNS} {RECORD_TABLES} {ACTIVE_RECORDS} AND record.id = $1",
            record_uuid,
        )
        return self.record_model(_record_data(row)) if row is not None else None

    async def links(self, record_id: str) -> list[LinkT]:
        try:
            record_uuid = UUID(record_id)
        except ValueError:
            return []
        rows = await self.connection.fetch(
            f"""
            SELECT {RECORD_COLUMNS}, link.relation
            {RECORD_TABLES}
            JOIN university_record_links AS link ON link.to_record_id = record.id
            JOIN university_records AS origin ON origin.id = link.from_record_id
            {ACTIVE_RECORDS} AND origin.id = $1 AND origin.archived_at IS NULL
                AND origin.source_id = record.source_id
            ORDER BY link.relation, record.id
            """,
            record_uuid,
        )
        links = []
        for row in rows:
            data = _record_data(row)
            relation = data.pop("relation")
            links.append(self.link_model({"relation": relation, "record": data}))
        return links
