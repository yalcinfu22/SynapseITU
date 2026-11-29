# WBS-14.3 database baseline

Start PostgreSQL 17 with pgvector from the repository root:

```bash
docker compose up -d --wait db
```

Apply revision 001 to a fresh database:

```bash
docker compose exec -T db sh -c \
  'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 --single-transaction -f /migrations/001_baseline.up.sql'
```

The database listens on `127.0.0.1:5432`. Set
`DB_PORT` to use another host port and `POSTGRES_PASSWORD` to set the initial
password of a new local volume.

For a disposable development database, downgrade revision 001 with the same
command and `001_baseline.down.sql`. This drops the baseline tables and their
data. The downgrade preserves the vector extension so it also works with
databases where the extension was installed before this revision.

The SQL is an initial implementation of the WBS-14.7 proposal for review.
It covers institutions, identity, student profiles, opportunities, full-text
search and 1024-dimensional opportunity embeddings with model provenance.
Run the paired scripts once per direction. Register revision 001 in the
shared Alembic chain in a follow-up PR before revision 002 (PR #54) merges.

## Integration tests

With the Compose database running, run this from the repository root:

```bash
(cd backend && SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest -q \
  ../tests/backend/integration/test_database_baseline.py)
```

Use `python -m pytest` in place of `uv run --locked --all-groups python -m pytest`
if pytest is already installed in your active environment. Each test creates
and drops its own temporary database in the local `db` container. The tests
leave the development database and its data intact. The regular
backend test suite skips these tests without `SYNAPSEITU_TEST_POSTGRES=1`.
