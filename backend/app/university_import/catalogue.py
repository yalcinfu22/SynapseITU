"""Fetch and validate a complete Dummy University catalogue before storing it."""

from dataclasses import dataclass

import httpx
from pydantic import TypeAdapter

from app.university_import.records import Lab, Position, Program, UniversityRecord


@dataclass(frozen=True)
class Catalogue:
    programs: list[Program]
    labs: list[Lab]
    positions: list[Position]


async def _fetch_records[T: UniversityRecord](
    client: httpx.AsyncClient, path: str, model: type[T], university_id: str
) -> list[T]:
    response = await client.get(path)
    response.raise_for_status()
    records = TypeAdapter(list[model]).validate_json(response.content)
    if len({record.id for record in records}) != len(records):
        raise ValueError(f"{path} returned duplicate record IDs")
    if any(record.university_id != university_id for record in records):
        raise ValueError(f"{path} returned records for a different university")
    return records


async def fetch_catalogue(client: httpx.AsyncClient, university_id: str) -> Catalogue:
    programs = await _fetch_records(client, "/programs", Program, university_id)
    labs = await _fetch_records(client, "/labs", Lab, university_id)
    positions = await _fetch_records(client, "/positions", Position, university_id)
    program_ids = {program.id for program in programs}
    lab_ids = {lab.id for lab in labs}
    for position in positions:
        if position.lab_id not in lab_ids:
            raise ValueError(f"Position {position.id!r} references an unknown lab")
        if position.program_id is not None and position.program_id not in program_ids:
            raise ValueError(f"Position {position.id!r} references an unknown program")
    return Catalogue(programs, labs, positions)
