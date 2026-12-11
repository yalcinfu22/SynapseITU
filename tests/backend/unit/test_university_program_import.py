import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest

from app.university_import.catalogue import fetch_catalogue
from app.university_import.postgres import UPSERT_RECORD, store_catalogue, store_program
from app.university_import.programs import fetch_program
from app.university_import.records import Program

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
        assert statement == UPSERT_RECORD
        assert first[1:] == second[1:]
        assert first[1:4] == (source_id, "program", PROGRAM["id"])
        assert json.loads(first[-1])["source_url"] == PROGRAM["source_url"]

    asyncio.run(run())


LAB = {
    "id": "lab-wireless",
    "university_id": PROGRAM["university_id"],
    "name": "Wireless Systems Lab",
    "description": "Research in wireless systems.",
    "updated_at": PROGRAM["updated_at"],
    "source_url": "http://dummy.test/labs/lab-wireless",
    "research_areas": ["Wireless"],
}
POSITION = {
    "id": "pos-wireless-ra",
    "university_id": PROGRAM["university_id"],
    "name": "Research Assistant",
    "description": "Help evaluate wireless systems.",
    "updated_at": PROGRAM["updated_at"],
    "source_url": "http://dummy.test/positions/pos-wireless-ra",
    "lab_id": LAB["id"],
    "program_id": PROGRAM["id"],
    "position_type": "Research Assistant",
    "status": "open",
    "application_deadline": "2027-03-01",
}


async def get_catalogue(**overrides):
    records = {"programs": [PROGRAM], "labs": [LAB], "positions": [POSITION]} | overrides

    def handler(request):
        return httpx.Response(200, json=records[request.url.path.removeprefix("/")])

    async with httpx.AsyncClient(
        base_url="http://dummy.test", transport=httpx.MockTransport(handler)
    ) as client:
        return await fetch_catalogue(client, "demo-uni")


def test_fetch_catalogue_validates_cross_references():
    catalogue = asyncio.run(
        get_catalogue(
            positions=[
                POSITION,
                POSITION
                | {
                    "id": "pos-without-program",
                    "program_id": None,
                },
            ]
        )
    )
    assert [program.id for program in catalogue.programs] == [PROGRAM["id"]]
    assert [lab.id for lab in catalogue.labs] == [LAB["id"]]
    assert catalogue.positions[0].lab_id == LAB["id"]
    assert catalogue.positions[0].program_id == PROGRAM["id"]
    assert catalogue.positions[1].program_id is None


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"labs": [LAB, LAB]}, "duplicate record IDs"),
        ({"labs": [LAB | {"university_id": "different"}]}, "different university"),
        ({"positions": [POSITION | {"lab_id": "missing"}]}, "unknown lab"),
        ({"positions": [POSITION | {"program_id": "missing"}]}, "unknown program"),
    ],
)
def test_fetch_catalogue_rejects_an_invalid_snapshot(overrides, message):
    with pytest.raises(ValueError, match=message):
        asyncio.run(get_catalogue(**overrides))


def test_store_catalogue_imports_parents_before_positions_and_reuses_links():
    class Connection:
        def __init__(self):
            self.rows = {}
            self.writes = []
            self.links = []
            self.in_transaction = False

        @asynccontextmanager
        async def transaction(self):
            self.in_transaction = True
            try:
                yield
            finally:
                self.in_transaction = False

        async def fetchval(self, query, *parameters):
            assert self.in_transaction
            if query == UPSERT_RECORD:
                row_id, source_id, kind, external_id, *_ = parameters
                key = (source_id, kind, external_id)
                if key in self.rows:
                    return None
                self.rows[key] = row_id
                self.writes.append(kind)
                return row_id
            if "FROM university_records" in query:
                return self.rows.get(parameters)
            return parameters[0]

        async def execute(self, query, *parameters):
            assert self.in_transaction
            if query.startswith("INSERT"):
                self.links.append(parameters)

    async def run():
        catalogue = await get_catalogue()
        source_id = uuid4()
        connection = Connection()
        assert await store_catalogue(connection, source_id, catalogue) == 3
        assert connection.writes == ["program", "lab", "position"]
        position_id = connection.rows[source_id, "position", POSITION["id"]]
        assert connection.links == [
            (position_id, "position_lab", connection.rows[source_id, "lab", LAB["id"]]),
            (position_id, "position_program", connection.rows[source_id, "program", PROGRAM["id"]]),
        ]
        assert await store_catalogue(connection, source_id, catalogue) == 0
        assert len(connection.links) == 2

    asyncio.run(run())
