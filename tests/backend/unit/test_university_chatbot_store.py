import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.university_import.chatbot_store import PostgresUniversityRecords

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def catalogue_record():
    return {
        "id": str(uuid4()),
        "kind": "program",
        "name": "MSc in Computer Science",
        "description": "Graduate study in computing.",
        "source_url": "https://example.edu/msc",
        "institution": "Demo University",
        "payload": json.dumps({"degree_level": "MSc", "private_field": "do not forward"}),
    }


async def test_active_records_project_public_fields_and_filter_by_kind(catalogue_record):
    connection = SimpleNamespace(fetch=AsyncMock(return_value=[catalogue_record]))
    store = PostgresUniversityRecords(connection, dict, dict)

    [record] = await store.active("program")

    query, kind = connection.fetch.await_args.args
    assert kind == "program"
    assert "record.archived_at IS NULL" in query
    assert record == {
        **{key: value for key, value in catalogue_record.items() if key != "payload"},
        "details": {"degree_level": "MSc"},
    }


async def test_get_and_links_accept_catalogue_uuids_and_hide_archived_records(catalogue_record):
    connection = SimpleNamespace(
        fetch=AsyncMock(return_value=[catalogue_record | {"relation": "position_program"}]),
        fetchrow=AsyncMock(return_value=catalogue_record),
    )
    store = PostgresUniversityRecords(connection, dict, dict)
    position_id = uuid4()

    record = await store.get(catalogue_record["id"])
    assert record is not None
    assert record["source_url"] == catalogue_record["source_url"]
    assert "record.archived_at IS NULL" in connection.fetchrow.await_args.args[0]

    [link] = await store.links(str(position_id))
    assert link == {"relation": "position_program", "record": record}
    query, record_id = connection.fetch.await_args.args
    assert record_id == position_id
    assert "record.archived_at IS NULL" in query
    assert "origin.archived_at IS NULL" in query
    assert "origin.source_id = record.source_id" in query


async def test_unknown_ids_and_database_failures_have_distinct_results():
    connection = SimpleNamespace(fetch=AsyncMock(), fetchrow=AsyncMock(return_value=None))
    store = PostgresUniversityRecords(connection, dict, dict)

    assert await store.get("invented-record-id") is None
    assert await store.links("invented-record-id") == []
    connection.fetchrow.assert_not_awaited()
    connection.fetch.assert_not_awaited()
    assert await store.get(str(uuid4())) is None

    connection.fetch.side_effect = RuntimeError("database unavailable")
    with pytest.raises(RuntimeError, match="database unavailable"):
        await store.active()
