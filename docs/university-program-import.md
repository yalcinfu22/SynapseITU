# WBS-13.2 Dummy University catalogue import

The data agent fetches programs, labs and positions from an enabled Dummy
University source. It validates the full snapshot before writing, then
stores programs and labs before positions in one transaction. A position's
required lab and optional program link resolve within that source. Each
record retains its source URL and stable ID. An unchanged import leaves
the records and links intact, and older snapshots cannot overwrite newer
records.

To import the full catalogue into an initialized database:

```bash
docker compose run --rm --entrypoint python migrate \
  -m app.university_import dummy-university
```

Append a program ID to import just that program. See the smoke test for
how to register a source in a disposable database.

## Test locally

From the repository root, run the HTTP and persistence unit tests:

```bash
(cd backend && python -m pytest -q ../tests/backend/unit/test_university_program_import.py)
```

Once this checkout includes the shared Dummy University service from PR #40,
start the database and seed API from the repository root:

```bash
docker compose up -d --wait db
DUMMY_UNIVERSITY_SCENARIO=baseline docker compose --profile university up -d --build --wait dummy-university
curl -fsS http://localhost:8001/programs/prog-cs-msc
docker compose build migrate
bash tests/backend/integration/smoke_university_catalogue_import.sh
```

The smoke test connects to `http://dummy-university:8000` on the Compose
network. Pass a different URL as the first argument to test another source.
For a host-run API reachable from Docker, use `http://host.docker.internal:8001`.

The smoke test creates and drops a temporary database. It applies Alembic
the baseline and catalogue SQL, imports the catalogue twice and
checks that all six seeded records, their source URLs and all three position
links are preserved. It also checks that the single-program command still works.

## Run the background agent

The Compose agent runs once at startup and then waits 24 hours between runs. A direct invocation without an interval runs once.
It imports all enabled sources in source-key order. A failed source gets up to
three retries with backoff, and other sources still run. Only complete Dummy
University snapshots can archive records missing from the source.

For a fresh local demo, register the fictional source explicitly after migrations:

```bash
docker compose run --rm --build migrate upgrade head
docker compose --profile university up -d --build --wait dummy-university
docker compose run --rm --entrypoint python migrate -m app.university_import.demo_sources
docker compose run --rm --build --entrypoint python university-agent -m app.university_import.agent
```

The registration command can be repeated without creating duplicates. It refuses to overwrite
an existing source with different settings or one that an operator disabled. To also register
the supported MIT public page, append `--include-public-page` to the registration command;
start the configured LLM provider before running the agent with that source enabled.

Register your sources before starting the worker. The smoke test shows how to
register a Dummy University API source. For the MIT Course Catalog's EECS
page, use an existing MIT institution ID and register this source:

```sql
INSERT INTO import_sources (id, institution_id, source_key, source_type, base_url)
SELECT gen_random_uuid(), id, 'mit-eecs-phd', 'public_page',
       'https://catalog.mit.edu/schools/engineering/electrical-engineering-computer-science/'
FROM institutions
WHERE id = '<MIT institution UUID>'
ON CONFLICT (source_key) DO UPDATE SET base_url = EXCLUDED.base_url
WHERE import_sources.source_type = 'public_page'
  AND import_sources.institution_id = EXCLUDED.institution_id;
```

Set the LLM provider settings in the root `.env` as for the main app. The
public-page source uses the existing LLM gateway to select a numbered passage
about doctoral study. The importer stores the selected source text and rejects
out-of-range selections.
The programme ID and provenance come from the configured source. This
checkpoint supports the MIT EECS page only.

### Verify the live public-page import

Start the configured model provider first. From the repository root, run:

```bash
docker compose up -d --wait db
docker compose build migrate university-agent
bash tests/backend/integration/smoke_university_catalogue_import.sh --public-page-only
```

This mode imports the live MIT page into a temporary PostgreSQL database. It
checks the stored programme, source URL and successful run status, then drops
the temporary database. It does not need the Dummy University service.

If the MIT page returns HTTP 200 and the agent reports `AIProviderError`,
start the bundled Ollama service and pull the model before retrying:

```bash
OLLAMA_PORT=127.0.0.1:11434 docker compose --profile ollama up -d ollama
docker compose --profile ollama exec ollama ollama pull qwen3.5:4b-q4_K_M
LLM_BASE_URL=http://ollama:11434/v1 LLM_MODEL=qwen3.5:4b-q4_K_M LLM_TIMEOUT_SECONDS=180 \
  bash tests/backend/integration/smoke_university_catalogue_import.sh --public-page-only
```

### Start the scheduler

After applying the catalogue schema, start the scheduler:

```bash
docker compose up -d --build university-agent
docker compose logs -f university-agent
```

For a one-off run, override the service's interval argument by invoking the
module through the tools image:

```bash
docker compose run --rm --build --entrypoint python university-agent -m app.university_import.agent
```

The Compose scheduler runs on startup and waits 24 hours (86,400 seconds) after
each run, per FR-66. Set `UNIVERSITY_IMPORT_INTERVAL_SECONDS` to override that
interval. Set `UNIVERSITY_IMPORT_RETRY_DELAY_SECONDS` to a positive finite number
(default 1); the three retry waits are that value, twice that value and four times that value.
For one-off runs, `--retry-delay-seconds` overrides the environment value.
On a CPU-only Ollama demo, set `LLM_TIMEOUT_SECONDS=180` in the Compose
environment if extraction takes longer than the default 12 seconds, and record
the configured timeout with the smoke-test result.

A transaction rollback, unavailable row lock or integrity constraint violation
during an import attempt rolls back its writes. After the bounded retries, the
agent records the source failure and continues with the next source. Database
connection failures and unexpected database errors still fail the run.
Check `import_runs` and `import_source_runs` for outcomes, attempts, counts and
errors. The source's `last_success_at` changes only after a successful import.

The smoke test also runs the agent twice and checks updates, archival and
persisted outcomes. Catalogue keyword search uses a PostgreSQL-generated
document based on the record name and description. PostgreSQL refreshes the
document on write and indexes only active records. The smoke test searches
before and after the agent runs to verify that changed text becomes searchable
and archived records disappear from results.
The same test simulates an HTTP 503 at the last catalogue endpoint and checks
that the agent logs four failed attempts while preserving the stored records,
their links and the last successful sync time.

The Alembic catalogue migration is revision `007` and follows `006`. With
revisions `001` through `006` in the same checkout, rerun the catalogue smoke
test with `SYNAPSEITU_CATALOGUE_ALEMBIC=1` to verify upgrade, downgrade to
`006`, and re-upgrade before the import checks.

## UC-18 regression test

With the local database running, from `backend/`:

```bash
SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest ../tests/backend/integration/test_university_scheduled_demo.py
```

The test uses a disposable migrated database, the actual dummy API via an in-process HTTP
transport, a synthetic MIT response and scripted LLM output. It checks repeat imports,
updated/archived records, retry timing, continued processing of the second source and retained
last-good records. It is not evidence of live MIT/Ollama connectivity.

CI runs this test with PostgreSQL enabled and checks that it reports a pass,
not a skip. The same CI step exercises migration, real dummy HTTP service
startup, repeat source registration, a one-off import, and scheduled startup
using an isolated Compose project. It asserts persisted records and completed
runs. Live MIT/Ollama and the admin status UI (#213) remain separate acceptance
gates; neither is claimed by these checks.

### Proposed WBS-2.2 feature-switch handoff (#222)

The existing per-source `enabled` flag controls whether the source is selected.
The dummy structured-data source does not call an LLM and should remain
independent of any AI switch. Proposed dedicated persisted key:
`ai_feature.university_import`, controlling only public-page LLM dispatch.
A missing, false, invalid or unavailable switch should prevent new LLM calls,
including retries; an already dispatched request may complete. Preserve the
last successfully imported records and continue structured imports; agree how
a disabled public-page attempt is represented in the run status contract.

Ask the administration owner to confirm the key, missing/false semantics,
initial value and status handling before introducing the coordinated schema,
settings reader and UI change. Until then public-page registration remains
explicit opt-in and operators can disable its source; this branch does not
claim enforcement of a global persisted switch or add a competing migration.


## Admin dashboard API (FR-69)

The router in `app.university_import.admin_api` provides these read-only routes:

- `GET /admin/university-import/runs?limit=20` lists recent runs and their source counts.
- `GET /admin/university-import/runs/{run_id}` includes each source's status,
  failure reason, source link, last successful update and record counts.

The router uses the shared current-user dependency and ADR-0004 error
format. The running application mounts it when authentication and PostgreSQL
are configured, using the existing SQLAlchemy engine pool. Only active admins
can read these routes. The **University data imports** item in Administration
opens `/administration/university-import`: recent runs, success/failure counts,
source details and last successful update. Reports are read-only. Refresh to
load the latest status. An internal Compose source URL may only be reachable
inside that network; the report preserves the source's configured address.

For the UC-25 / E07 authorization and real-database integration regression, run
`SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest ../tests/backend/integration/test_university_import_admin_runtime.py`
from `backend/` after starting the test database.

## Chatbot catalogue reads (WBS-10.3)

When the chatbot tools are wired into the backend, pass the PostgreSQL catalogue
adapter as their university records store. The adapter accepts the shared
PostgreSQL pool and the validators from the chatbot port:

```python
from app.chatbot_tools.ports import RecordLink, UniversityRecord
from app.university_import.chatbot_store import PostgresUniversityRecords

records = PostgresUniversityRecords(
    pool, UniversityRecord.model_validate, RecordLink.model_validate
)
```

The adapter provides `active`, `get`, and `links`. It filters archived records
and linked targets, returns source URLs, and exposes only the detail fields
used by the chatbot. The catalogue smoke test checks these reads against
PostgreSQL after an import and archive operation.
