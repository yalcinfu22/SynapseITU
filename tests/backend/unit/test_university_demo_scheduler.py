"""UC-18 scheduler and explicit demo registration contracts."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.university_import.agent import retry_delay, run_source
from app.university_import.demo_sources import DUMMY, MIT, register_sources


class Connection:
    def __init__(self):
        self.execute = AsyncMock()
        self.fetchrow = AsyncMock(return_value=None)

    @asynccontextmanager
    async def transaction(self):
        yield


def test_retry_doubles_configured_delay_and_stops_after_three_retries():
    connection = Connection()
    importer = AsyncMock(side_effect=ValueError("invalid upstream data"))
    sleep = AsyncMock()

    assert not asyncio.run(
        run_source(connection, uuid4(), {"id": uuid4()}, importer, sleep=sleep, initial_delay=2.5)
    )
    assert importer.await_count == 4
    assert [call.args[0] for call in sleep.await_args_list] == [2.5, 5.0, 10.0]
    assert connection.execute.await_args.args[-2:] == (4, "ValueError")


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "invalid"])
def test_retry_delay_rejects_invalid_config(value):
    with pytest.raises(ValueError):
        retry_delay(value)


def test_register_demo_sources_is_explicit_and_public_page_is_opt_in():
    connection = Connection()
    assert asyncio.run(register_sources(connection)) == [DUMMY.key]
    assert connection.execute.await_count == 2
    assert connection.execute.await_args.args[-4:] == (
        DUMMY.key,
        DUMMY.kind,
        DUMMY.url,
        DUMMY.university_id,
    )

    connection = Connection()
    assert asyncio.run(register_sources(connection, include_public_page=True)) == [
        DUMMY.key,
        MIT.key,
    ]
    assert connection.execute.await_count == 4


def test_existing_source_is_preserved_and_conflicts_are_refused():
    connection = Connection()
    connection.fetchrow.return_value = {
        "source_type": DUMMY.kind,
        "base_url": DUMMY.url,
        "external_university_id": DUMMY.university_id,
        "enabled": True,
    }
    assert asyncio.run(register_sources(connection)) == [DUMMY.key]
    connection.execute.assert_not_awaited()

    connection.fetchrow.return_value["enabled"] = False
    with pytest.raises(ValueError, match="different settings"):
        asyncio.run(register_sources(connection))
    connection.execute.assert_not_awaited()
