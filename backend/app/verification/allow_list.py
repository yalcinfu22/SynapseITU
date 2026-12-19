"""Add a domain to the allow-list of the e-mail verification (WBS-1.2; FR-02, US-04).

US-04 assumes that a domain allow-list exists (for example ``itu.edu.tr``). An operator makes
it exist with this command; the application has no page for it.

    python -m app.verification.allow_list "Istanbul Technical University" itu.edu.tr \\
        --website https://www.itu.edu.tr

In Compose the backend image has the module (the migrate image does not):
``docker compose run --rm --no-deps --entrypoint /app/backend/.venv/bin/python backend
-m app.verification.allow_list "Istanbul Technical University" itu.edu.tr``.
The command reads ``DATABASE_URL``. A second run with the same values changes nothing.
"""

import argparse
import asyncio
import os
import re
from uuid import uuid4

from sqlalchemy import text

from app.db import Database, create_engine

# Labels of letters, digits and hyphens, with at least one dot: "itu.edu.tr", not "itu".
DOMAIN = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")


async def add_domain(
    database: Database, *, institution: str, domain: str, website: str | None = None
) -> str:
    """Adds ``domain`` for the institution with this name, and the institution if it is new.

    One transaction. A domain belongs to one institution (it is the key of
    ``institution_domains``), so a domain of another institution is refused.
    """
    name = " ".join(institution.split())
    domain = domain.strip().lower()
    if not name:
        raise ValueError("the institution name is empty")
    if not DOMAIN.fullmatch(domain):
        raise ValueError(f"{domain!r} is not a domain such as itu.edu.tr")
    async with database.transaction():
        session = database.session()
        owner = await session.scalar(
            text(
                "SELECT i.name FROM institution_domains d JOIN institutions i "
                "ON i.id = d.institution_id WHERE d.domain = :domain"
            ),
            {"domain": domain},
        )
        if owner is not None:
            if owner != name:
                raise ValueError(f"{domain} is already the domain of another institution: {owner}")
            return f"{domain} is already on the allow-list of {name}"
        institution_id = await session.scalar(
            text("SELECT id FROM institutions WHERE name = :name ORDER BY id LIMIT 1"),
            {"name": name},
        )
        if institution_id is None:
            institution_id = uuid4()
            await session.execute(
                text("INSERT INTO institutions (id, name, website) VALUES (:id, :name, :website)"),
                {"id": institution_id, "name": name, "website": website},
            )
        await session.execute(
            text("INSERT INTO institution_domains (domain, institution_id) VALUES (:domain, :id)"),
            {"domain": domain, "id": institution_id},
        )
    return f"added {domain} to the allow-list of {name}"


async def _run(institution: str, domain: str, website: str | None) -> str:
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        return await add_domain(
            Database(engine), institution=institution, domain=domain, website=website
        )
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("institution", help='the name, for example "Istanbul Technical University"')
    parser.add_argument("domain", help="the e-mail domain, for example itu.edu.tr")
    parser.add_argument("--website", help="the web address of a new institution")
    args = parser.parse_args()
    if "DATABASE_URL" not in os.environ:
        parser.exit(1, "Set DATABASE_URL.\n")
    try:
        print(asyncio.run(_run(args.institution, args.domain, args.website)))
    except ValueError as error:
        parser.exit(1, f"Not added: {error}\n")


if __name__ == "__main__":
    main()
