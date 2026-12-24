"""Helpers for the PostgreSQL integration tests (Compose database, backend/migrations/README.md).

Every test module creates its own databases from ``template0`` and drops them, so the
development database is untouched.
"""

import asyncio
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

requires_postgres = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with the local Compose database running",
)

BACKEND = Path(__file__).resolve().parents[3] / "backend"
USER = os.environ.get("POSTGRES_USER", "synapseitu")
PASSWORD = os.environ.get("POSTGRES_PASSWORD", "synapseitu-local")
PORT = os.environ.get("DB_PORT", "5432")


def url(database: str) -> str:
    return f"postgresql://{USER}:{PASSWORD}@127.0.0.1:{PORT}/{database}"


def query(database: str, sql: str, *args):
    """Run one statement; returns its rows. Works in sync and in async tests: inside a running
    event loop, ``asyncio.run`` is not allowed, so the query runs on a short-lived thread."""

    async def run():
        connection = await asyncpg.connect(url(database))
        try:
            return await connection.fetch(sql, *args)
        finally:
            await connection.close()

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(run())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, run()).result()


def alembic(database: str, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url(database)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def new_database(revision: str | None = "head") -> str:
    name = f"synapseitu_test_{uuid4().hex}"
    query("postgres", f"CREATE DATABASE {name} TEMPLATE template0")
    if revision:
        alembic(name, "upgrade", revision)
    return name


def drop_database(name: str) -> None:
    query("postgres", f"DROP DATABASE {name} WITH (FORCE)")


def add_user(database: str, user_id, role: str = "owner") -> None:
    query(
        database,
        "INSERT INTO users (id, email, name, password_hash, role) "
        "VALUES ($1, $2, 'Test user', 'not-a-real-hash', $3)",
        user_id,
        f"{user_id}@demo.edu",
        role,
    )


def export_data(client, password: str, database: str | None = None):
    """Start a data export through the routes, let the worker build it, and give the answer
    of its download (#253); the start's answer when the start is refused. ``client`` is an
    open TestClient of an app with a database. With ``database``, a failed attempt is tried
    again at once instead of after its pause."""
    start = client.post("/data-exports", json={"password": password})
    if start.status_code != 202:
        return start
    worker = client.app.state.data_export_worker
    for _ in range(200):  # the app's own background pass may hold the job for a moment
        client.portal.call(worker.run_once)
        if client.get("/data-exports/latest").json()["state"] != "preparing":
            break
        if database is not None:
            query(
                database,
                "UPDATE data_export_jobs SET available_at = clock_timestamp() "
                "WHERE state = 'preparing' AND claim_id IS NULL",
            )
        time.sleep(0.05)
    return client.get(f"/data-exports/{start.json()['id']}/file")
