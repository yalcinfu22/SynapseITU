"""Store imported programs by source, record type and external ID."""

import hashlib
import json
from uuid import UUID, uuid4

from app.university_import.programs import Program

UPSERT_PROGRAM = """
INSERT INTO university_records (
    id, source_id, record_type, external_id, name, description,
    source_url, source_updated_at, payload_hash, payload
) VALUES ($1, $2, 'program', $3, $4, $5, $6, $7, $8, $9::jsonb)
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


async def store_program(connection, source_id: UUID, program: Program) -> str:
    payload = json.dumps(
        program.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    stored_id = await connection.fetchval(
        UPSERT_PROGRAM,
        uuid4(),
        source_id,
        program.id,
        program.name,
        program.description,
        str(program.source_url),
        program.updated_at,
        hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        payload,
    )
    return "stored" if stored_id is not None else "unchanged"
