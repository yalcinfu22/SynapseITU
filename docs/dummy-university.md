# WBS-13.1 — Dummy University REST API

This is a **fictional**, standalone FastAPI service and seed dataset for use by the
SynapseITU University Data Agent (WBS-13.2). It does not connect to any real university.

## Start locally

From the repository root:

```bash
docker compose up -d --build dummy-university
```

Open [the dummy university Swagger UI](http://localhost:8001/docs) on the host.
From the shared Compose network, the Data Agent uses
`http://dummy-university:8000`. The host port binds to loopback.

## Import demo scenarios

The default is `baseline`. Set `DUMMY_UNIVERSITY_SCENARIO=updated` to revise
the first programme and remove one position. Set it to `failing` to make
catalogue endpoints return 503 and exercise the agent's source retries.
Recreate only the dummy service when switching scenarios:

```bash
DUMMY_UNIVERSITY_SCENARIO=updated docker compose up -d dummy-university
DUMMY_UNIVERSITY_SCENARIO=failing docker compose up -d dummy-university
DUMMY_UNIVERSITY_SCENARIO=baseline docker compose up -d dummy-university
```

## REST contract

| Endpoint | Description |
| --- | --- |
| `GET /health` | Liveness check |
| `GET /programs` and `GET /programs/{record_id}` | Seeded degree programs |
| `GET /labs` and `GET /labs/{record_id}` | Seeded research labs |
| `GET /positions` and `GET /positions/{record_id}` | Seeded research positions |
| `GET /openapi.json` | Machine-readable OpenAPI contract |

Responses have stable IDs, a fictional university ID, record details, an
`updated_at` timestamp, and an absolute `source_url` pointing to the same
record in the dummy service. `lab_id` and `program_id` connect positions to
related records. Unknown record IDs return HTTP 404. Lists are read-only.

## Tests / acceptance

From repo root, run:

```bash
cd backend
uv sync --locked --all-groups
uv run --locked ruff check . ../tests/backend
uv run --locked ruff format --check . ../tests/backend
uv run --locked python -m pytest -q
```

The WBS-13.1 contract tests live in
`tests/backend/unit/test_dummy_university.py`. The Docker CI test stage also
runs them automatically. Deployment to **staging** requires the DevOps owner
to add the service to the staging environment; this example only proves local
container interoperability.
