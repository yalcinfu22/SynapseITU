"""Make a registered account an administrator (WBS-2.2; FR-16, US-01).

"Admin accounts are created by the team, not by self-registration" (Requirements
Specification). The user management routes refuse an administrator grant
(``admin_provisioning_required``); this operator command is the provisioning:

    python -m app.admin.grant lead@itu.edu.tr

In Compose the backend image has the module (the migrate image does not):
``docker compose run --rm --no-deps --entrypoint /app/backend/.venv/bin/python backend
-m app.admin.grant lead@itu.edu.tr``. The person registers and verifies the address first,
like every user. The command reads ``DATABASE_URL``. A second run changes nothing.
"""

import argparse
import asyncio
import os

from sqlalchemy import text

from app.db import Database, create_engine


async def grant_admin(database: Database, email: str) -> str:
    """Sets the role of the account with this address to ``admin``. One transaction."""
    email = email.strip().lower()
    async with database.transaction():
        session = database.session()
        row = (
            await session.execute(
                text(
                    "SELECT id, role, suspended_at, verified_at FROM users"
                    " WHERE email = :email FOR UPDATE"
                ),
                {"email": email},
            )
        ).one_or_none()
        if row is None:
            raise ValueError(f"No account has the address {email}. Register it first.")
        if row.suspended_at is not None:
            raise ValueError(f"The account {email} is suspended.")
        if row.verified_at is None:
            raise ValueError(f"The account {email} is not verified. Verify the address first.")
        if row.role == "admin":
            return f"{email} is already an administrator"
        await session.execute(
            text("UPDATE users SET role = 'admin' WHERE id = :id"), {"id": row.id}
        )
    return f"{email} is now an administrator"


async def _run(email: str) -> str:
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        return await grant_admin(Database(engine), email)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("email", help="the address of a registered account")
    args = parser.parse_args()
    if "DATABASE_URL" not in os.environ:
        parser.exit(1, "Set DATABASE_URL.\n")
    try:
        print(asyncio.run(_run(args.email)))
    except ValueError as error:
        parser.exit(1, f"Not changed: {error}\n")


if __name__ == "__main__":
    main()
