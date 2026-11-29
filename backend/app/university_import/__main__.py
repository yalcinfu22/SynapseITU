"""Run a single-program import against a registered Dummy University source."""

import argparse
import asyncio
import os

import asyncpg
import httpx

from app.university_import.postgres import store_program
from app.university_import.programs import fetch_program


async def import_one(source_key: str, program_id: str) -> str:
    connection = await asyncpg.connect(
        host=os.environ.get("POSTGRES_HOST", "db"),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.environ["POSTGRES_DB"],
    )
    try:
        source = await connection.fetchrow(
            """
            SELECT id, base_url, external_university_id FROM import_sources
            WHERE source_key = $1 AND source_type = 'dummy_api' AND enabled
            """,
            source_key,
        )
        if source is None:
            raise ValueError(f"No enabled Dummy University source matches {source_key!r}")
        async with httpx.AsyncClient(base_url=source["base_url"], timeout=10.0) as client:
            program = await fetch_program(client, program_id, source["external_university_id"])
        return await store_program(connection, source["id"], program)
    finally:
        await connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_key")
    parser.add_argument("program_id")
    args = parser.parse_args()
    try:
        result = asyncio.run(import_one(args.source_key, args.program_id))
    except (httpx.HTTPError, ValueError) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(f"{args.program_id}: {result}")


if __name__ == "__main__":
    main()
