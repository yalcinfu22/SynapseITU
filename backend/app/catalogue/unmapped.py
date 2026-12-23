"""List the skill and interest texts of the database that are not in the catalogue yet.

A student or an owner can still type a text that is no entry. Such a text is compared by the
word rule of the search, not as an entry. This operator command shows which texts those are, so
that a team member adds each one to ``app/catalogue/terms.py`` as a spelling of an entry or as a
new entry (a pull request, reviewed like code):

    python -m app.catalogue.unmapped

In Compose the backend image has the module: ``docker compose run --rm --no-deps --entrypoint
/app/backend/.venv/bin/python backend -m app.catalogue.unmapped``. The command reads
``DATABASE_URL``. It only reads, in a read-only transaction. The output has the text and two
numbers: no user, no e-mail address and no opportunity. A text is what a person typed, so keep
the output on your computer.
"""

import argparse
import asyncio
import os
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import text

from app.catalogue.lookup import Kind, find, key
from app.db import Database, create_engine


@dataclass(frozen=True)
class Texts:
    profile_skills: list[str]
    required_skills: list[str]
    profile_interests: list[str]


@dataclass(frozen=True)
class Row:
    kind: Kind
    text: str  # the spelling that is used most
    profiles: int  # times in a profile
    requirements: int  # times in a requirement


@dataclass
class _Group:
    spellings: Counter = field(default_factory=Counter)
    profiles: int = 0
    requirements: int = 0


def unmapped(texts: Texts) -> list[Row]:
    """The texts that no entry has as a spelling: one row for each, the most used first.

    "Three.js", "three js" and "THREE.JS" are one row: the key of the catalogue groups them.
    """
    groups: dict[tuple[Kind, str], _Group] = {}
    places: tuple[tuple[Kind, list[str], str], ...] = (
        ("skill", texts.profile_skills, "profiles"),
        ("skill", texts.required_skills, "requirements"),
        ("interest", texts.profile_interests, "profiles"),
    )
    for kind, values, place in places:
        for value in values:
            spelling = " ".join(value.split())
            if not spelling or find(kind, spelling) is not None:
                continue
            group = groups.setdefault((kind, key(spelling) or spelling.casefold()), _Group())
            group.spellings[spelling] += 1
            setattr(group, place, getattr(group, place) + 1)
    rows = [
        Row(kind, group.spellings.most_common(1)[0][0], group.profiles, group.requirements)
        for (kind, _), group in groups.items()
    ]
    return sorted(rows, key=lambda r: (-(r.profiles + r.requirements), r.text.casefold(), r.kind))


def report(rows: list[Row]) -> str:
    if not rows:
        return "Each text is an entry of the catalogue."
    lines = [f"{'kind':<9}{'profiles':>9}{'requirements':>14}  text"]
    lines += [f"{r.kind:<9}{r.profiles:>9}{r.requirements:>14}  {r.text}" for r in rows]
    return "\n".join(lines)


async def read(database: Database) -> Texts:
    """The texts of the three places. One read-only transaction: the command cannot write."""
    async with database.transaction():
        session = database.session()
        await session.execute(text("SET TRANSACTION READ ONLY"))

        async def column(sql: str) -> list[str]:
            return [value for (value,) in await session.execute(text(sql)) if value is not None]

        return Texts(
            profile_skills=await column(
                "SELECT jsonb_array_elements_text(skills) FROM student_profiles"
            ),
            required_skills=await column(
                "SELECT threshold->>'skill' FROM opportunity_requirements WHERE rule_type = 'skill'"
            ),
            profile_interests=await column(
                "SELECT jsonb_array_elements_text(interests) FROM student_profiles"
            ),
        )


async def _run() -> list[Row]:
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        return unmapped(await read(Database(engine)))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--limit", type=int, default=200, help="the most rows to print")
    args = parser.parse_args()
    if "DATABASE_URL" not in os.environ:
        parser.exit(1, "Set DATABASE_URL.\n")
    print(report(asyncio.run(_run())[: max(args.limit, 0)]))


if __name__ == "__main__":
    main()
