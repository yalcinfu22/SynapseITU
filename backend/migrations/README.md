# WBS-14.3 database migrations

From the repository root, start PostgreSQL and build the Alembic tools image:

```bash
docker compose up -d --wait db
docker compose build migrate
```

## Fresh database

Apply the revision chain and verify the recorded revision:

```bash
docker compose run --rm migrate upgrade head
docker compose run --rm migrate current
```

The baseline is revision `001` and its reviewed SQL lives next to this README.
Later revisions extend the same chain. Reuse `migrations.sql.execute_script`
for file-based SQL. The helper sends the complete file to PostgreSQL, including
semicolons in comments and string literals. For migration 002, set
`down_revision = "001"` in its Alembic revision.

## Local database already initialized by the original SQL script

Use this only if you already applied `001_baseline.up.sql` successfully to
this database and it has no other schema migrations or Alembic history:

```bash
docker compose run --rm migrate stamp 001
docker compose run --rm migrate upgrade head
docker compose run --rm migrate current
```

Stamping records the current revision without replaying the SQL. Run
`upgrade head` directly on a fresh database.

Use `docker compose run --rm migrate downgrade base` only on a disposable
database. It drops the baseline tables and their data. The downgrade leaves
pgvector installed because it may have existed before revision 001.

## Integration tests

With the `db` service running and the migration image built:

```bash
(cd backend && SYNAPSEITU_TEST_POSTGRES=1 python -m pytest -q \
  ../tests/backend/integration/test_database_baseline.py)
```

The tests use separate temporary databases, verify upgrade/downgrade/upgrade,
and cover stamping a manually initialized database with existing data. Without
the flag, the regular backend suite skips these Docker-backed tests.
