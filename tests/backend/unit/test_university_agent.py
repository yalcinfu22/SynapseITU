import json
from contextlib import asynccontextmanager
from functools import partial
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.ai.errors import AIResponseError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.university_import import agent
from app.university_import.postgres import CatalogueResult
from app.university_import.public_page import MIT_EECS_PROGRAM_URL, fetch_public_program

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class RunConnection:
    def __init__(self, sources, *, locked=True):
        self.sources = sources
        self.locked = locked
        self.commands = []

    async def fetchval(self, query, *_):
        assert "pg_try_advisory_lock" in query
        return self.locked

    async def fetch(self, query):
        assert "WHERE enabled" in query
        return self.sources

    async def execute(self, query, *parameters):
        self.commands.append((query, parameters))

    @asynccontextmanager
    async def transaction(self):
        yield


async def test_agent_retries_and_continues_after_one_source_fails():
    failing, recovering = uuid4(), uuid4()
    connection = RunConnection([{"id": failing}, {"id": recovering}])
    sleep = AsyncMock()
    calls = []

    async def importer(_, source):
        source_id = source["id"]
        calls.append(source_id)
        if source_id == failing or calls.count(recovering) == 1:
            raise httpx.ConnectError("Upstream is unavailable")
        return CatalogueResult(seen=6, changed=2, archived=1)

    assert await agent.run_all(connection, importer, sleep=sleep) == "partial"
    assert calls == [failing] * 4 + [recovering] * 2
    assert [call.args for call in sleep.await_args_list] == [(1,), (2,), (4,), (1,)]
    success = [args for sql, args in connection.commands if "records_seen = $4" in sql]
    assert [args[1:] for args in success] == [(recovering, 2, 6, 2, 1)]
    failures = [args for sql, args in connection.commands if "attempts = $3, error_reason" in sql]
    assert [args[1:] for args in failures] == [(failing, 4, "ConnectError")]
    assert connection.commands[-2][1][-1] == "partial"
    assert "pg_advisory_unlock" in connection.commands[-1][0]


@pytest.mark.parametrize("error_name", ["SerializationError", "CheckViolationError"])
async def test_persistence_error_exhausts_source_retries_and_continues(error_name):
    asyncpg = pytest.importorskip("asyncpg")
    failing, following = uuid4(), uuid4()
    rolled_back = []

    class RollbackConnection(RunConnection):
        @asynccontextmanager
        async def transaction(self):
            try:
                yield
            except asyncpg.PostgresError as error:
                rolled_back.append(type(error).__name__)
                raise

    connection = RollbackConnection([{"id": failing}, {"id": following}])

    async def importer(_, source):
        if source["id"] == failing:
            raise getattr(asyncpg, error_name)("sensitive record contents")
        return CatalogueResult(seen=1, changed=1, archived=0)

    assert await agent.run_all(connection, importer, sleep=AsyncMock()) == "partial"
    assert rolled_back == [error_name] * agent.MAX_ATTEMPTS
    failures = [args for sql, args in connection.commands if "attempts = $3, error_reason" in sql]
    assert [args[1:] for args in failures] == [(failing, agent.MAX_ATTEMPTS, error_name)]
    successes = [args for sql, args in connection.commands if "records_seen = $4" in sql]
    assert [args[1:] for args in successes] == [(following, 1, 1, 1, 0)]


async def test_incomplete_http_snapshot_is_never_written(monkeypatch):
    source = {
        "id": uuid4(),
        "source_type": "dummy_api",
        "base_url": "http://dummy-university:8000",
        "external_university_id": "demo-uni",
    }
    connection = RunConnection([source])
    paths = []

    def respond(request):
        paths.append(request.url.path)
        status = 503 if request.url.path == "/positions" else 200
        return httpx.Response(status, json=[])

    client_factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(respond))
    sync = AsyncMock()
    monkeypatch.setattr(agent.httpx, "AsyncClient", client_factory)
    monkeypatch.setattr(agent, "sync_catalogue", sync)
    async with client_factory() as client:
        gateway = LLMGateway(FakeLLM([]))

        async def importer(conn, selected):
            return await agent.import_source(conn, selected, client, gateway)

        outcome = await agent.run_all(connection, importer, sleep=AsyncMock())

    assert outcome == "failed"
    assert paths == ["/programs", "/labs", "/positions"] * 4
    sync.assert_not_awaited()
    assert not any("SET last_success_at" in sql for sql, _ in connection.commands)
    failures = [args for sql, args in connection.commands if "attempts = $3, error_reason" in sql]
    assert [args[1:] for args in failures] == [(source["id"], 4, "HTTP 503")]


async def test_agent_skips_when_another_run_holds_the_lock():
    connection = RunConnection([], locked=False)
    importer = AsyncMock()
    assert await agent.run_all(connection, importer) == "skipped"
    importer.assert_not_awaited()
    assert not connection.commands


async def test_scheduler_waits_between_runs_and_closes_each_connection(monkeypatch):
    connections = [AsyncMock(), AsyncMock()]
    connect = AsyncMock(side_effect=connections)
    run_all = AsyncMock(side_effect=["succeeded", "partial"])
    sleep = AsyncMock(side_effect=[None, InterruptedError])
    request = AsyncMock(
        side_effect=AssertionError("The scheduler test must not make HTTP requests")
    )
    client_factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(request))
    monkeypatch.setattr(agent.httpx, "AsyncClient", client_factory)
    monkeypatch.setattr(agent, "connect_database", connect)
    monkeypatch.setattr(agent, "run_all", run_all)
    monkeypatch.setattr(agent.asyncio, "sleep", sleep)

    with pytest.raises(InterruptedError):
        await agent.run_agent(3600)

    assert [call.args for call in sleep.await_args_list] == [(3600,), (3600,)]
    request.assert_not_awaited()
    for connection in connections:
        connection.close.assert_awaited_once()


PAGE_TEXT = "The EECS doctoral programme includes supervised research."


def page_response(request):
    assert str(request.url) == MIT_EECS_PROGRAM_URL
    return httpx.Response(
        200,
        text=(
            "<main><script>hidden doctoral text</script>"
            f"<p>{'Undergraduate information. ' * 1000}</p>"
            "<p>The EECS <strong>doctoral</strong> programme includes supervised research.</p>"
            "<p>Doctoral applicants should review the admissions requirements.</p></main>"
        ),
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


async def test_public_program_keeps_configured_identity_and_source_url():
    backend = FakeLLM([json.dumps({"passage_id": 1})])
    async with httpx.AsyncClient(transport=httpx.MockTransport(page_response)) as client:
        program = await fetch_public_program(
            client, LLMGateway(backend), MIT_EECS_PROGRAM_URL, "test-university"
        )

    assert program.id == "mit-eecs-phd"
    assert program.updated_at is None
    assert str(program.source_url) == MIT_EECS_PROGRAM_URL
    assert program.description == PAGE_TEXT
    assert backend.calls[0]["messages"][-1]["content"] == (
        f"1: {PAGE_TEXT}\n2: Doctoral applicants should review the admissions requirements."
    )


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"passage_id": 3}, ValueError),
        (
            {"passage_id": 1, "description": "An invented description"},
            AIResponseError,
        ),
    ],
)
async def test_public_program_rejects_unsupported_extraction(answer, error):
    gateway = LLMGateway(FakeLLM([json.dumps(answer)]), max_retries=0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(page_response)) as client:
        with pytest.raises(error):
            await fetch_public_program(client, gateway, MIT_EECS_PROGRAM_URL, "test-university")


async def test_public_program_rejects_unknown_urls_before_fetching():
    handler = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="No public-page extractor"):
            await fetch_public_program(
                client,
                LLMGateway(FakeLLM([])),
                "https://other.example/",
                "test-university",
            )
    handler.assert_not_called()
