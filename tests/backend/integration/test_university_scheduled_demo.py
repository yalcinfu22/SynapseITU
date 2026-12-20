"""UC-18: exercise both configured sources against a disposable migrated database."""

from functools import partial
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import httpx
from app.university_import.demo_sources import register_sources
from postgres import add_user, drop_database, new_database, requires_postgres, url

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.db import create_engine, session_factory
from app.dummy_university.main import create_app
from app.outbox import PostgresOutbox
from app.university_import import agent
from app.university_import.failure_notifications import TOPICS

pytestmark = requires_postgres


async def test_scheduled_import_refreshes_catalogue_and_isolates_source_failure():
    name = new_database()
    admin = uuid4()
    try:
        add_user(name, admin, "admin")
        connection = await asyncpg.connect(url(name))
        try:
            assert await register_sources(connection, include_public_page=True) == [
                "dummy-university",
                "mit-eecs-phd",
            ]
            assert await register_sources(connection, include_public_page=True) == [
                "dummy-university",
                "mit-eecs-phd",
            ]
            assert await connection.fetchval("SELECT count(*) FROM import_sources") == 2
            assert (
                await connection.fetchval(
                    "SELECT count(DISTINCT institution_id) FROM import_sources"
                )
                == 2
            )

            def public_page(_):
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text="<p>The doctoral programme offers research in computer science.</p>",
                )

            sleep = AsyncMock()
            async with httpx.AsyncClient(transport=httpx.MockTransport(public_page)) as client:
                gateway = LLMGateway(FakeLLM(['{"passage_id": 1}'] * 4))

                async def importer(conn, source):
                    return await agent.import_source(conn, source, client, gateway)

                async def run(scenario):
                    factory = partial(
                        httpx.AsyncClient, transport=httpx.ASGITransport(app=create_app(scenario))
                    )
                    with patch.object(agent.httpx, "AsyncClient", factory):
                        return await agent.run_all(
                            connection, importer, sleep=sleep, initial_delay=2
                        )

                assert await run("baseline") == "succeeded"
                assert await run("baseline") == "succeeded"
                assert await connection.fetchval("SELECT count(*) FROM university_records") == 7
                assert await run("updated") == "succeeded"
                assert (
                    await connection.fetchval(
                        "SELECT count(*) FROM university_records WHERE archived_at IS NOT NULL"
                    )
                    == 1
                )
                assert "distributed AI" in await connection.fetchval(
                    "SELECT description FROM university_records WHERE external_id='prog-cs-msc'"
                )
                before = await connection.fetch("SELECT * FROM university_records ORDER BY id")
                last_success = await connection.fetchval(
                    "SELECT last_success_at FROM import_sources WHERE source_key='dummy-university'"
                )

                assert await run("failing") == "partial"
                assert [call.args[0] for call in sleep.await_args_list] == [2, 4, 8]
                assert (
                    await connection.fetch("SELECT * FROM university_records ORDER BY id") == before
                )
                assert (
                    await connection.fetchval(
                        "SELECT last_success_at FROM import_sources WHERE source_key='dummy-university'"
                    )
                    == last_success
                )
                reports = await connection.fetch(
                    """
                    SELECT source_key, status, attempts, error_reason
                    FROM import_source_runs AS report
                    JOIN import_sources AS source ON source.id = report.source_id
                    WHERE report.run_id = (
                        SELECT id FROM import_runs ORDER BY started_at DESC LIMIT 1
                    )
                    ORDER BY source_key
                    """
                )
                assert [tuple(row) for row in reports] == [
                    ("dummy-university", "failed", 4, "HTTP 503"),
                    ("mit-eecs-phd", "succeeded", 1, None),
                ]
                engine = create_engine(url(name))
                try:
                    worker = PostgresOutbox(session_factory(engine))
                    assert await worker.process_notification(TOPICS)
                    assert not await worker.process_notification(TOPICS)
                    notice = await connection.fetchrow(
                        "SELECT recipient_id,kind,object_id FROM notifications"
                    )
                    assert notice["recipient_id"] == admin
                    assert notice["kind"] == "university_import_failed"
                    assert notice["object_id"] == await connection.fetchval(
                        "SELECT id FROM import_runs ORDER BY started_at DESC LIMIT 1"
                    )
                finally:
                    await engine.dispose()
        finally:
            await connection.close()
    finally:
        drop_database(name)
