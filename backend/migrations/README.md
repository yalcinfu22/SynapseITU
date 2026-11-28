# WBS-14.3 database baseline

Start PostgreSQL 17 with pgvector from the repository root:

```bash
docker compose -f compose.db.yml up -d --wait
```

Apply revision 001 to a fresh database:

```bash
docker compose -f compose.db.yml exec -T db psql \
  -U synapseitu -d synapseitu -v ON_ERROR_STOP=1 --single-transaction \
  -f /migrations/001_baseline.up.sql
```

The database listens on `127.0.0.1:5432`. Set
`SYNAPSEITU_LOCAL_DB_PORT` to use another host port and
`SYNAPSEITU_LOCAL_DB_PASSWORD` to set the initial password of a new local volume.

For a disposable development database, downgrade revision 001 with the same
command and `001_baseline.down.sql`. This drops the baseline tables and their
data. The downgrade preserves the vector extension so it also works with
databases where the extension was installed before this revision.

The SQL is an initial implementation of the WBS-14.7 proposal for review.
It covers institutions, identity, student profiles, opportunities, full-text
search and 1024-dimensional opportunity embeddings with model provenance.
Run the paired scripts once per direction. Register them in the shared
Alembic revision chain after the migration tooling and schema are reviewed.

## Integration tests

With the Compose database running, run this from the repository root:

```bash
(cd backend && SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest -q \
  ../tests/backend/integration/test_database_baseline.py)
```

Use `python -m pytest` in place of `uv run --locked --all-groups python -m pytest`
if pytest is already installed in your active environment. Each test creates
and drops its own temporary database in the local `db` container. The tests
leave the `synapseitu` development database and its data intact. The regular
backend test suite skips these tests without `SYNAPSEITU_TEST_POSTGRES=1`.
