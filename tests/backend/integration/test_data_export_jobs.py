"""The data export as a background job on PostgreSQL (#253): the start and its 24-hour rule,
the worker's lease and three attempts, the notice, the owner-only download, the expiry and
the deletion of the account."""

import asyncio
import base64
import io
import zipfile
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.auth.passwords import hash_password
from app.data_export.account import AccountExporter, SqlCredentials
from app.data_export.jobs import SqlExportJobs
from app.data_export.service import DataExportService
from app.db import Database, create_engine, session_factory
from app.main import create_app

pytestmark = requires_postgres

PASSWORD = "correct horse battery"
HASH = hash_password(PASSWORD)


@pytest.fixture(scope="module")
def database():
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture(autouse=True)
def no_jobs(database):
    """Each test sees only its own jobs: a claim takes any user's job."""
    query(database, "DELETE FROM data_export_jobs")


def user(database, role="student") -> CurrentUser:
    user_id = uuid4()
    add_user(database, user_id, role)
    query(database, "UPDATE users SET password_hash = $1 WHERE id = $2", HASH, user_id)
    return CurrentUser(user_id, role, True)


def jobs_of(database, user_id):
    return query(
        database,
        "SELECT id, state, attempt_count, content IS NOT NULL AS has_file, expires_at, "
        "finished_at FROM data_export_jobs WHERE user_id = $1 ORDER BY created_at",
        user_id,
    )


def notices_of(database, user_id):
    return query(
        database,
        "SELECT kind, object_kind, object_id FROM notifications WHERE recipient_id = $1",
        user_id,
    )


def retry_now(database):
    query(
        database,
        "UPDATE data_export_jobs SET available_at = clock_timestamp() "
        "WHERE state = 'preparing' AND claim_id IS NULL",
    )


class Exporting:
    """Exporters that fail a number of times first, or always."""

    def __init__(self, failures=0):
        self.failures = failures
        self.calls = 0

    async def export(self, user):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError("database went away")
        return []


def app_for(database, current, *, exporter=None, max_content_bytes=None):
    """The real app on the database; with ``exporter``, a service with only that exporter."""
    service = None
    if exporter is not None:
        engine = create_engine(url(database))
        db = Database(engine)
        kwargs = {} if max_content_bytes is None else {"max_content_bytes": max_content_bytes}
        service = DataExportService(
            SqlCredentials(db),
            [AccountExporter(db), exporter],
            jobs=SqlExportJobs(session_factory(engine)),
            transaction=db.snapshot,
            **kwargs,
        )
    app = create_app(database_url=url(database), data_export_service=service)
    app.dependency_overrides[authenticate] = lambda: current[0]
    return app


def unzip(response) -> dict[str, bytes]:
    raw = base64.b64decode(response.json()["content_base64"])
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_an_export_is_built_notified_and_downloaded_only_by_its_user(database):
    ayse, bora = user(database), user(database)
    current = [ayse]
    app = app_for(database, current)
    with TestClient(app) as client:
        start = client.post("/data-exports", json={"password": PASSWORD})
        assert start.status_code == 202, start.text
        job = start.json()
        assert job["state"] == "preparing"

        again = client.post("/data-exports", json={"password": PASSWORD})
        assert (again.status_code, again.json()["error"]["code"]) == (429, "export_rate_limited")

        for _ in range(50):  # the app's own pass may have taken the job already
            client.portal.call(app.state.data_export_worker.run_once)
            if client.get("/data-exports/latest").json()["state"] == "ready":
                break
        latest = client.get("/data-exports/latest").json()
        assert latest["state"] == "ready" and latest["id"] == job["id"]

        [row] = jobs_of(database, ayse.id)
        assert row["has_file"] and row["attempt_count"] == 1
        assert row["expires_at"] - row["finished_at"] == timedelta(hours=24)
        assert [tuple(n) for n in notices_of(database, ayse.id)] == [
            ("data_export_ready", "data_export", row["id"])
        ]

        mine = client.get(f"/data-exports/{job['id']}/file")
        assert mine.status_code == 200, mine.text
        assert mine.headers["cache-control"] == "no-store"
        files = unzip(mine)
        assert {"README.txt", "account.json"} <= set(files)

        current[0] = bora
        other = client.get(f"/data-exports/{job['id']}/file")
        assert (other.status_code, other.json()["error"]["code"]) == (404, "export_not_found")
        assert client.get("/data-exports/latest").json() is None
        current[0] = None
        assert client.get(f"/data-exports/{job['id']}/file").status_code == 401


def test_a_failing_export_is_tried_three_times_then_reported(database):
    ayse = user(database)
    exporter = Exporting(failures=99)
    app = app_for(database, [ayse], exporter=exporter)
    with TestClient(app) as client:
        job = client.post("/data-exports", json={"password": PASSWORD}).json()
        for _ in range(50):
            client.portal.call(app.state.data_export_worker.run_once)
            if client.get("/data-exports/latest").json()["state"] != "preparing":
                break
            retry_now(database)

        latest = client.get("/data-exports/latest").json()
        assert latest["state"] == "failed"
        assert latest["next_export_at"] == job["next_export_at"]
        assert exporter.calls == 3
        [row] = jobs_of(database, ayse.id)
        assert (row["attempt_count"], row["has_file"]) == (3, False)
        assert [n["kind"] for n in notices_of(database, ayse.id)] == ["data_export_failed"]
        resp = client.get(f"/data-exports/{job['id']}/file")
        assert (resp.status_code, resp.json()["error"]["code"]) == (409, "export_not_ready")

        # A failed export also counts: one export in 24 hours (#253).
        resp = client.post("/data-exports", json={"password": PASSWORD})
        assert (resp.status_code, resp.json()["error"]["code"]) == (429, "export_rate_limited")


def test_a_second_attempt_can_succeed(database):
    ayse = user(database)
    exporter = Exporting(failures=1)
    app = app_for(database, [ayse], exporter=exporter)
    with TestClient(app) as client:
        client.post("/data-exports", json={"password": PASSWORD})
        for _ in range(50):
            client.portal.call(app.state.data_export_worker.run_once)
            if client.get("/data-exports/latest").json()["state"] != "preparing":
                break
            retry_now(database)
        assert client.get("/data-exports/latest").json()["state"] == "ready"
    [row] = jobs_of(database, ayse.id)
    assert (row["attempt_count"], row["has_file"]) == (2, True)
    assert [n["kind"] for n in notices_of(database, ayse.id)] == ["data_export_ready"]


def test_a_too_large_export_fails_without_another_attempt(database):
    ayse = user(database)
    app = app_for(database, [ayse], exporter=Exporting(), max_content_bytes=10)
    with TestClient(app) as client:
        client.post("/data-exports", json={"password": PASSWORD})
        for _ in range(50):
            client.portal.call(app.state.data_export_worker.run_once)
            if client.get("/data-exports/latest").json()["state"] != "preparing":
                break
    [row] = jobs_of(database, ayse.id)
    assert (row["state"], row["attempt_count"]) == ("failed", 1)


def test_an_expired_file_is_removed_and_its_link_answers_410(database):
    ayse = user(database)
    app = app_for(database, [ayse])
    with TestClient(app) as client:
        job = client.post("/data-exports", json={"password": PASSWORD}).json()
        for _ in range(50):
            client.portal.call(app.state.data_export_worker.run_once)
            if client.get("/data-exports/latest").json()["state"] == "ready":
                break
        query(
            database,
            "UPDATE data_export_jobs SET expires_at = clock_timestamp() - interval '1 second' "
            "WHERE user_id = $1",
            ayse.id,
        )
        # Expired at once, also before the cleanup has run.
        resp = client.get(f"/data-exports/{job['id']}/file")
        assert (resp.status_code, resp.json()["error"]["code"]) == (410, "export_expired")

        client.portal.call(app.state.data_export_worker.run_once)
        [row] = jobs_of(database, ayse.id)
        assert (row["state"], row["has_file"]) == ("expired", False)
        assert client.get("/data-exports/latest").json()["state"] == "expired"
        # An expired export still counts: one export in 24 hours.
        resp = client.post("/data-exports", json={"password": PASSWORD})
        assert (resp.status_code, resp.json()["error"]["code"]) == (429, "export_rate_limited")

    query(
        database,
        "UPDATE data_export_jobs SET created_at = created_at - interval '25 hours' "
        "WHERE user_id = $1",
        ayse.id,
    )
    with TestClient(app_for(database, [ayse])) as client:
        assert client.post("/data-exports", json={"password": PASSWORD}).status_code == 202


async def test_a_lost_lease_gives_the_job_to_the_next_claim(database):
    ayse = user(database)
    engine = create_engine(url(database))
    try:
        jobs = SqlExportJobs(session_factory(engine))
        job = await jobs.start(ayse.id)
        first = await jobs.claim()
        assert first is not None and first.job_id == job.id and first.attempt == 1
        assert (first.user.id, first.user.role) == (ayse.id, "student")
        assert await jobs.claim() is None  # held by the lease

        query(database, "UPDATE data_export_jobs SET available_at = clock_timestamp()")
        second = await jobs.claim()
        assert second is not None and second.attempt == 2
        assert not await jobs.complete(first, "late.zip", b"late")  # the lease is gone
        assert await jobs.complete(second, "data.zip", b"zip")
        [row] = jobs_of(database, ayse.id)
        assert (row["state"], row["attempt_count"]) == ("ready", 2)

        # A third lease that ends fails the job at the next claim, and tells the user.
        bora = user(database)
        await jobs.start(bora.id)
        for _ in range(3):
            assert await jobs.claim() is not None
            query(database, "UPDATE data_export_jobs SET available_at = clock_timestamp()")
        assert await jobs.claim() is None
        [row] = jobs_of(database, bora.id)
        assert (row["state"], row["attempt_count"]) == ("failed", 3)
        [outbox] = query(
            database,
            "SELECT payload->>'outcome' AS outcome FROM outbox_events "
            "WHERE topic = 'data_export.finished' AND subject_id = $1",
            bora.id,
        )
        assert outbox["outcome"] == "failed"
    finally:
        await engine.dispose()


async def test_a_file_at_its_expiry_is_expired_and_never_an_error(database):
    ayse = user(database)
    engine = create_engine(url(database))
    try:
        jobs = SqlExportJobs(session_factory(engine))
        job = await jobs.start(ayse.id)
        assert await jobs.complete(await jobs.claim(), "data.zip", b"zip")
        [row] = jobs_of(database, ayse.id)
        # One time for both: exactly 24 hours.
        assert row["expires_at"] - row["finished_at"] == timedelta(hours=24)

        query(
            database,
            "UPDATE data_export_jobs SET expires_at = clock_timestamp() + interval '300 ms' "
            "WHERE id = $1",
            job.id,
        )
        assert (await jobs.download(ayse.id, job.id)).state == "ready"
        # Read again and again while the expiry passes: ready with its file, or expired.
        for _ in range(40):
            got = await jobs.download(ayse.id, job.id)
            assert (got.state, got.content) in {("ready", b"zip"), ("expired", None)}
            await asyncio.sleep(0.02)
        assert (await jobs.download(ayse.id, job.id)).state == "expired"

        # At its expiry exactly, the file is expired.
        query(
            database,
            "UPDATE data_export_jobs SET expires_at = clock_timestamp() WHERE id = $1",
            job.id,
        )
        assert (await jobs.download(ayse.id, job.id)).state == "expired"
    finally:
        await engine.dispose()


async def test_two_starts_at_the_same_moment_give_one_job(database):
    ayse = user(database)
    engine = create_engine(url(database))
    try:
        jobs = SqlExportJobs(session_factory(engine))
        results = await asyncio.gather(*(jobs.start(ayse.id) for _ in range(5)))
    finally:
        await engine.dispose()
    assert sum(r is not None for r in results) == 1
    assert len(jobs_of(database, ayse.id)) == 1


async def test_a_deleted_account_leaves_no_job_and_no_file(database):
    ayse = user(database)
    engine = create_engine(url(database))
    try:
        jobs = SqlExportJobs(session_factory(engine))
        await jobs.start(ayse.id)
        claim = await jobs.claim()
        query(database, "DELETE FROM users WHERE id = $1", ayse.id)
        # The job was running during the deletion: its result is not kept anywhere.
        assert not await jobs.complete(claim, "data.zip", b"zip")
    finally:
        await engine.dispose()
    assert jobs_of(database, ayse.id) == []
    assert query(database, "SELECT 1 FROM data_export_jobs WHERE user_id = $1", ayse.id) == []


def test_the_migration_goes_down_and_up_again():
    name = new_database()
    try:
        alembic(name, "downgrade", "profile_languages")
        assert query(name, "SELECT to_regclass('data_export_jobs') AS t")[0]["t"] is None
        alembic(name, "upgrade", "head")
        assert query(name, "SELECT to_regclass('data_export_jobs') AS t")[0]["t"] is not None
    finally:
        drop_database(name)
