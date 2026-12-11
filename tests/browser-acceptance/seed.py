"""Test-only. Create a fresh loopback database, apply the reviewed schema and seed synthetic data.

Prints the new database name. Refuses non-loopback hosts. Never point it at an existing database.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path

import asyncpg

from app.auth.passwords import hash_password

ROOT = Path(__file__).resolve().parents[2]
# The boards, posts and reports schema is the teammate's reviewed SQL at this exact commit (#71).
BOARDS = "f461b8d578ae06b9e7a915129267d0e90638b36f"
PINNED = (
    "001_baseline.up.sql",
    "002_opportunity_requirements.up.sql",
    "003_boards_and_posts.up.sql",
    "004_votes_answers_memberships_reports.up.sql",
)
DRAFTS = (
    "docs/database-design/drafts/auth-sessions.up.sql",
    "docs/database-design/drafts/admin-settings-audit.up.sql",
    "docs/database-design/drafts/delivery.up.sql",
)


def schema() -> list[str]:
    statements = []
    for name in PINNED:
        statements.append(
            subprocess.check_output(
                ["git", "show", f"{BOARDS}:backend/migrations/{name}"], cwd=ROOT, text=True
            )
        )
    return [*statements, *((ROOT / path).read_text() for path in DRAFTS)]


PASSWORD = "synthetic browser password"
USERS = {  # id, email, role, suspended
    "student": (uuid.UUID(int=0xA1), "student@example.edu", "student", False),
    "admin": (uuid.UUID(int=0xA2), "admin@example.edu", "admin", False),
    "suspended": (uuid.UUID(int=0xA3), "suspended@example.edu", "student", True),
}
NOTICES = ("answers", "deadlines", "application_status")
THREAD = uuid.UUID(int=0xD1)  # reported, visible
SECOND = uuid.UUID(int=0xD2)  # reported, left untouched
HIDDEN = uuid.UUID(int=0xD3)  # already hidden, closed report
REPORTS = {  # id, status, post, minutes after the base time
    "hide": (uuid.UUID(int=0xE1), "open", THREAD, 1),
    "second": (uuid.UUID(int=0xE2), "open", SECOND, 2),
    "closed": (uuid.UUID(int=0xE3), "resolved", HIDDEN, 3),
    "targetless": (uuid.UUID(int=0xE4), "open", None, 4),
}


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
            for statement in schema():
                await conn.execute(statement)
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
            board = await conn.fetchval("SELECT id FROM group_boards WHERE scope='general'")
            for post, title, visibility in (
                (THREAD, "Synthetic thread one", "visible"),
                (SECOND, "Synthetic thread two", "visible"),
                (HIDDEN, "Synthetic thread three", "hidden"),
            ):
                await conn.execute(
                    "INSERT INTO posts(id,board_id,author_id,author_role,kind,title,body,visibility) "
                    "VALUES ($1,$2,$3,'student','discussion',$4,$5,$6)",
                    post,
                    board,
                    student,
                    title,
                    f"Synthetic body of {title}. <b>plain text</b>",
                    visibility,
                )
            for key, (rid, status, post, minute) in REPORTS.items():
                await conn.execute(
                    "INSERT INTO reports(id,reporter_id,post_id,reason,status,created_at,resolved_at) "
                    "VALUES ($1,$2,$3,$4,$5,timestamptz '2026-12-01 10:00:00+00' + ($6 * interval '1 minute'),"
                    "CASE WHEN $5 = 'open' THEN NULL ELSE timestamptz '2026-12-02 10:00:00+00' END)",
                    rid,
                    USERS["suspended"][0],
                    post,
                    f"Synthetic reason for {key}. <i>plain text</i>",
                    status,
                    float(minute),
                )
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
