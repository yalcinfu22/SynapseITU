"""Store imported university records by source, record type and external ID."""

import hashlib
import json
import os
from dataclasses import dataclass
from uuid import UUID, uuid4

from app.university_import.catalogue import Catalogue
from app.university_import.records import Position, Program, UniversityRecord

UPSERT_RECORD = """
INSERT INTO university_records (
    id, source_id, record_type, external_id, name, description,
    source_url, source_updated_at, payload_hash, payload
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb)
ON CONFLICT (source_id, record_type, external_id) DO UPDATE
SET name = EXCLUDED.name,
    description = EXCLUDED.description,
    source_url = EXCLUDED.source_url,
    source_updated_at = EXCLUDED.source_updated_at,
    payload_hash = EXCLUDED.payload_hash,
    payload = EXCLUDED.payload,
    archived_at = NULL
WHERE (university_records.source_updated_at IS NULL
       OR university_records.source_updated_at <= EXCLUDED.source_updated_at)
  AND (university_records.payload_hash IS DISTINCT FROM EXCLUDED.payload_hash
       OR university_records.archived_at IS NOT NULL)
RETURNING id
"""


async def connect_database():
    import asyncpg

    return await asyncpg.connect(
        host=os.environ.get("POSTGRES_HOST", "db"),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.environ["POSTGRES_DB"],
    )


async def _store_record(
    connection, source_id: UUID, kind: str, record: UniversityRecord
) -> UUID | None:
    payload = json.dumps(
        record.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return await connection.fetchval(
        UPSERT_RECORD,
        uuid4(),
        source_id,
        kind,
        record.id,
        record.name,
        record.description,
        str(record.source_url),
        record.updated_at,
        hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        payload,
    )


async def store_program(connection, source_id: UUID, program: Program) -> str:
    stored_id = await _store_record(connection, source_id, "program", program)
    return "stored" if stored_id is not None else "unchanged"


async def _replace_position_links(connection, source_id: UUID, stored_id: UUID, position: Position):
    await connection.execute(
        "DELETE FROM university_record_links WHERE from_record_id = $1", stored_id
    )
    for kind, external_id in (("lab", position.lab_id), ("program", position.program_id)):
        if external_id is None:
            continue
        target_id = await connection.fetchval(
            """
            SELECT id FROM university_records
            WHERE source_id = $1 AND record_type = $2 AND external_id = $3
            """,
            source_id,
            kind,
            external_id,
        )
        if target_id is None:
            raise ValueError(f"Position {position.id!r} references a missing {kind}")
        await connection.execute(
            "INSERT INTO university_record_links (from_record_id, relation, to_record_id) "
            "VALUES ($1, $2, $3)",
            stored_id,
            f"position_{kind}",
            target_id,
        )


@dataclass(frozen=True)
class CatalogueResult:
    seen: int
    changed: int
    archived: int


async def sync_catalogue(
    connection, source_id: UUID, catalogue: Catalogue, *, archive_missing: bool = False
) -> CatalogueResult:
    """Store one validated snapshot atomically and return the record counts."""
    changed = 0
    async with connection.transaction():
        await connection.fetchval(
            "SELECT id FROM import_sources WHERE id = $1 FOR UPDATE", source_id
        )
        for kind, records in (("program", catalogue.programs), ("lab", catalogue.labs)):
            for record in records:
                stored_id = await _store_record(connection, source_id, kind, record)
                changed += stored_id is not None
        for position in catalogue.positions:
            stored_id = await _store_record(connection, source_id, "position", position)
            if stored_id is not None:
                await _replace_position_links(connection, source_id, stored_id, position)
                changed += 1
        archived = 0
        if archive_missing:
            for kind, records in (
                ("program", catalogue.programs),
                ("lab", catalogue.labs),
                ("position", catalogue.positions),
            ):
                archived += await connection.fetchval(
                    """
                    WITH archived AS (
                        UPDATE university_records SET archived_at = now()
                        WHERE source_id = $1 AND record_type = $2 AND archived_at IS NULL
                          AND NOT (external_id = ANY($3::text[]))
                        RETURNING 1
                    )
                    SELECT count(*) FROM archived
                    """,
                    source_id,
                    kind,
                    [record.id for record in records],
                )
    seen = len(catalogue.programs) + len(catalogue.labs) + len(catalogue.positions)
    return CatalogueResult(seen, changed, archived)


async def store_catalogue(connection, source_id: UUID, catalogue: Catalogue) -> int:
    return (await sync_catalogue(connection, source_id, catalogue)).changed


async def search_active_records(connection, query: str, *, limit: int = 10):
    """Return active catalogue matches with their source and institution."""
    if limit < 1:
        raise ValueError("Search limit must be positive")
    return await connection.fetch(
        """
        SELECT record.id, record.record_type, record.name, record.description,
               record.source_url, institution.name AS institution
        FROM university_records AS record
        JOIN import_sources AS source ON source.id = record.source_id
        JOIN institutions AS institution ON institution.id = source.institution_id
        CROSS JOIN plainto_tsquery('simple'::regconfig, $1) AS terms(query)
        WHERE record.archived_at IS NULL AND record.search_document @@ terms.query
        ORDER BY ts_rank(record.search_document, terms.query) DESC, record.id
        LIMIT $2::integer
        """,
        query,
        limit,
    )
