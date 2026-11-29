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

Register the draft catalogue SQL in Alembic after revision 002 is available.
Scheduling, retries, public-page extraction, archival and the Admin status API
are later WBS-13.2 steps.
