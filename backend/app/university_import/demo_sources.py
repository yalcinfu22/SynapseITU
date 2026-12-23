"""Explicit, repeatable registration of the UC-18 demo sources."""

import argparse
import asyncio
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from app.university_import.postgres import connect_database
from app.university_import.public_page import MIT_EECS_PROGRAM_URL


@dataclass(frozen=True)
class DemoSource:
    key: str
    institution: str
    kind: str
    url: str
    university_id: str

    @property
    def institution_id(self) -> UUID:
        return uuid5(NAMESPACE_URL, f"synapseitu:demo-institution:{self.key}")


DUMMY = DemoSource(
    "dummy-university", "Demo University", "dummy_api", "http://dummy-university:8000", "demo-uni"
)
MIT = DemoSource("mit-eecs-phd", "MIT", "public_page", MIT_EECS_PROGRAM_URL, "mit-eecs-phd")


async def register_sources(connection, *, include_public_page: bool = False) -> list[str]:
    """Create missing demo sources; never overwrite operator-managed sources or settings."""
    sources = (DUMMY, MIT) if include_public_page else (DUMMY,)
    async with connection.transaction():
        for source in sources:
            existing = await connection.fetchrow(
                """
                SELECT source_type, base_url, external_university_id, enabled
                FROM import_sources WHERE source_key = $1
                """,
                source.key,
            )
            if existing is not None:
                if (
                    existing["source_type"] != source.kind
                    or existing["base_url"] != source.url
                    or existing["external_university_id"] != source.university_id
                    or not existing["enabled"]
                ):
                    raise ValueError(
                        f"Source {source.key!r} already exists with different settings"
                    )
                continue
            await connection.execute(
                """
                INSERT INTO institutions (id, name) VALUES ($1, $2)
                ON CONFLICT (id) DO NOTHING
                """,
                source.institution_id,
                source.institution,
            )
            await connection.execute(
                """
                INSERT INTO import_sources
                    (id, institution_id, source_key, source_type, base_url, external_university_id)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                uuid5(NAMESPACE_URL, f"synapseitu:demo-source:{source.key}"),
                source.institution_id,
                source.key,
                source.kind,
                source.url,
                source.university_id,
            )
    return [source.key for source in sources]


async def run(include_public_page: bool) -> list[str]:
    connection = await connect_database()
    try:
        return await register_sources(connection, include_public_page=include_public_page)
    finally:
        await connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-public-page", action="store_true", help="also register the supported MIT page"
    )
    args = parser.parse_args()
    try:
        sources = asyncio.run(run(args.include_public_page))
    except ValueError as error:
        parser.exit(1, f"Demo source registration failed: {error}\n")
    print("Registered sources: " + ", ".join(sources))


if __name__ == "__main__":
    main()
