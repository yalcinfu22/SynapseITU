import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.university_import.postgres import UPSERT_PROGRAM, store_program
from app.university_import.programs import Program, fetch_program

PROGRAM = {
    "id": "prog-cs-msc",
    "university_id": "demo-uni",
    "name": "MSc in Computer Science",
    "description": "Graduate computing programme.",
    "updated_at": "2026-11-01T12:00:00Z",
    "source_url": "http://dummy.test/programs/prog-cs-msc",
    "department": "Computer Science",
    "degree_level": "MSc",
}


def fetch(handler, program_id=PROGRAM["id"]):
    async def run():
        async with httpx.AsyncClient(
            base_url="http://dummy.test", transport=httpx.MockTransport(handler)
        ) as client:
            return await fetch_program(client, program_id, "demo-uni")

    return asyncio.run(run())


def test_fetch_program_preserves_provenance():
    def handler(request):
        assert request.url.path == "/programs/prog-cs-msc"
        return httpx.Response(200, json=PROGRAM)

    program = fetch(handler)
    assert program.degree_level == "MSc"
    assert str(program.source_url) == PROGRAM["source_url"]


@pytest.mark.parametrize(
    "change",
    [
        {"id": "different-program"},
        {"university_id": "different-university"},
        {"name": " "},
        {"source_url": "not-a-url"},
        {"updated_at": "2026-11-01T12:00:00"},
    ],
)
def test_fetch_rejects_invalid_content(change):
    with pytest.raises(ValueError):
        fetch(lambda _: httpx.Response(200, json=PROGRAM | change))


def test_fetch_propagates_missing_program():
    with pytest.raises(httpx.HTTPStatusError):
        fetch(lambda _: httpx.Response(404))


def test_store_passes_stable_identity_and_payload_to_postgres():
    class Connection:
        queries = []

        async def fetchval(self, query, *parameters):
            self.queries.append((query, parameters))
            return parameters[0] if len(self.queries) == 1 else None

    async def run():
        source_id = uuid4()
        connection = Connection()
        program = Program.model_validate(PROGRAM)
        assert await store_program(connection, source_id, program) == "stored"
        assert await store_program(connection, source_id, program) == "unchanged"

        (statement, first), (_, second) = connection.queries
        assert statement == UPSERT_PROGRAM
        assert first[1:] == second[1:]
        assert first[1:3] == (source_id, PROGRAM["id"])
        assert json.loads(first[-1])["source_url"] == PROGRAM["source_url"]

    asyncio.run(run())
