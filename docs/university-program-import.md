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
how to register a source in a disposable database while revision 003 is a
draft.

## Test locally

From the repository root, run the HTTP and persistence unit tests:

```bash
(cd backend && python -m pytest -q ../tests/backend/unit/test_university_program_import.py)
```

For the live smoke test, start the WBS-13.1 Dummy University service on port
8001. If its existing container is stopped, run
`docker start synapseitu-dummy-university-1`. If it does not exist, use a
separate checkout of the WBS-13.1 branch to build it:

```bash
git worktree add --detach /tmp/synapseitu-dummy-api origin/amr/wbs-13.1-dummy-university
docker compose -p synapseitu-dummy -f /tmp/synapseitu-dummy-api/compose.dummy-university.yml \
  up -d --build --no-deps dummy-university
```

Then, from this checkout:

```bash
curl -fsS http://localhost:8001/programs/prog-cs-msc
docker compose up -d --wait db
docker compose build migrate
bash tests/backend/integration/smoke_university_catalogue_import.sh
```

The smoke test creates and drops a temporary database. It applies Alembic
revision 001 and the draft catalogue SQL, imports the catalogue twice and
checks that all six seeded records, their source URLs and all three position
links are preserved. It also checks that the single-program command still works.

## Run the background agent

The agent runs once at startup and then waits one hour between runs by default.
It imports all enabled sources in source-key order. A failed source gets up to
three retries with backoff, and other sources still run. Only complete Dummy
University snapshots can archive records missing from the source.

Register your sources before starting the worker. The smoke test shows how to
register a Dummy University API source. For the MIT EECS public page, use an
existing MIT institution ID and register this source:

```sql
INSERT INTO import_sources (id, institution_id, source_key, source_type, base_url)
SELECT gen_random_uuid(), id, 'mit-eecs-phd', 'public_page',
       'https://www.eecs.mit.edu/academics/graduate-programs/'
FROM institutions
WHERE id = '<MIT institution UUID>'
ON CONFLICT (source_key) DO NOTHING;
```

Set the LLM provider settings in the root `.env` as for the main app. The
public-page source uses the existing LLM gateway to select an exact passage
for the programme description and rejects passages absent from the page.
The programme ID and provenance come from the configured source. This
checkpoint supports the MIT EECS page only.

After applying the catalogue schema, start the scheduler:

```bash
docker compose up -d --build university-agent
docker compose logs -f university-agent
```

For a one-off run, override the service's interval argument by invoking the
module through the tools image:

```bash
docker compose run --rm --entrypoint python university-agent -m app.university_import.agent
```

Set `UNIVERSITY_IMPORT_INTERVAL_SECONDS` to change the recurring interval.
Check `import_runs` and `import_source_runs` for outcomes, attempts, counts and
errors. The source's `last_success_at` changes only after a successful import.

The smoke test also runs the agent twice and checks updates, archival and
persisted outcomes. Catalogue keyword search uses a PostgreSQL-generated
document based on the record name and description. PostgreSQL refreshes the
document on write and indexes only active records. The smoke test searches
before and after the agent runs to verify that changed text becomes searchable
and archived records disappear from results.

Register the draft catalogue SQL in Alembic after revision 002 is available.
The Admin status API and chatbot adapter are separate integration steps.
