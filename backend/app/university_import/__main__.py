"""Import a programme or a full catalogue from a registered Dummy University source."""

import argparse
import asyncio
import os

import asyncpg
import httpx

from app.university_import.catalogue import fetch_catalogue
from app.university_import.postgres import store_catalogue, store_program
from app.university_import.programs import fetch_program


async def run_import(source_key: str, program_id: str | None) -> str:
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
            if program_id is not None:
                program = await fetch_program(client, program_id, source["external_university_id"])
                result = await store_program(connection, source["id"], program)
                return f"{program_id}: {result}"

            catalogue = await fetch_catalogue(client, source["external_university_id"])
        changed = await store_catalogue(connection, source["id"], catalogue)
        total = len(catalogue.programs) + len(catalogue.labs) + len(catalogue.positions)
        return (
            f"catalogue: programs={len(catalogue.programs)} labs={len(catalogue.labs)} "
            f"positions={len(catalogue.positions)} stored={changed} unchanged={total - changed}"
        )
    finally:
        await connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_key")
    parser.add_argument("program_id", nargs="?", help="omit to import the full catalogue")
    args = parser.parse_args()
    try:
        result = asyncio.run(run_import(args.source_key, args.program_id))
    except (httpx.HTTPError, ValueError) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(result)


if __name__ == "__main__":
    main()
