# WBS-13.2 first program import

The data agent can fetch a program from an enabled Dummy University source,
validate its identity and fields, and store it in the PostgreSQL catalogue.
Rerunning the same import keeps the original row. Changes update that row and
older snapshots leave the current record intact. The catalogue keeps the URL
returned by the university API.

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
bash tests/backend/integration/smoke_university_program_import.sh
```

The smoke test creates and drops a temporary database. It applies Alembic
revision 001 and the draft catalogue SQL, imports the same program twice and
checks that only one row exists and that the row has a source URL.

Register the draft catalogue SQL in Alembic after revision 002 is available.
Labs, positions, scheduling, public-page extraction, archival and the Admin
status API are later WBS-13.2 steps.
