"""Test-only. Create a fresh loopback database, apply the reviewed schema and seed synthetic data.

Prints the new database name. Refuses non-loopback hosts. Never point it at an existing database.
"""

import asyncio
import os
import sys
import uuid
from pathlib import Path

import asyncpg

from app.auth.passwords import hash_password

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = (
    "backend/migrations/001_baseline.up.sql",
    "backend/migrations/002_opportunity_requirements.up.sql",
    "docs/database-design/drafts/auth-sessions.up.sql",
    "docs/database-design/drafts/admin-settings-audit.up.sql",
    "docs/database-design/drafts/delivery.up.sql",
)
PASSWORD = "synthetic browser password"
USERS = {  # id, email, role, suspended
    "student": (uuid.UUID(int=0xA1), "student@example.edu", "student", False),
    "admin": (uuid.UUID(int=0xA2), "admin@example.edu", "admin", False),
    "suspended": (uuid.UUID(int=0xA3), "suspended@example.edu", "student", True),
}
NOTICES = ("answers", "deadlines", "application_status")


async def main() -> None:
    host = os.environ.get("DB_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        raise SystemExit("The browser fixture accepts only a loopback database host.")
    connect = dict(
        host=host,
        port=int(os.environ["DB_PORT"]),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )
    name = f"synapseitu_browser_{uuid.uuid4().hex}"
    admin = await asyncpg.connect(database="postgres", **connect)
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    conn = await asyncpg.connect(database=name, **connect)
    try:
        async with conn.transaction():
            for path in SCHEMA:
                await conn.execute((ROOT / path).read_text())
            hashed = hash_password(PASSWORD)
            for uid, email, role, suspended in USERS.values():
                await conn.execute(
                    "INSERT INTO users(id,name,email,password_hash,role,verified_at,suspended_at) "
                    "VALUES ($1,'Synthetic',$2,$3,$4,now(),CASE WHEN $5 THEN now() END)",
                    uid,
                    email,
                    hashed,
                    role,
                    suspended,
                )
            student = USERS["student"][0]
            for index, kind in enumerate(NOTICES):
                key = f"browser-fixture-{index}"
                await conn.execute(
                    "INSERT INTO notification_receipts(recipient_id,event_key,outcome) "
                    "VALUES ($1,$2,'created')",
                    student,
                    key,
                )
                await conn.execute(
                    "INSERT INTO notifications(id,recipient_id,event_key,kind,object_kind,object_id,"
                    "created_at) VALUES ($1,$2,$3,$4,'post',$5,now() - ($6::float8 * interval '1 minute'))",
                    uuid.UUID(int=0xB0 + index),
                    student,
                    key,
                    kind,
                    uuid.UUID(int=0xC0 + index),
                    float(index),
                )
    finally:
        await conn.close()
    sys.stdout.write(name)


asyncio.run(main())
