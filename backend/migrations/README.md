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

Each revision runs reviewed SQL that lives next to this README:

| Revision | SQL | Content | WBS |
|---|---|---|---|
| `001` | `001_baseline.*.sql` | Institutions, users, profiles, opportunities, embeddings | 14.3 |
| `002` | `002_opportunity_requirements.*.sql` | Opportunity requirements, `opportunities.published_at` | 5.1 |
| `003` | `003_boards_and_posts.*.sql` | Questions & Discussions boards and posts | 9.1 |
| `004` | `004_votes_answers_memberships_reports.*.sql` | Votes, accepted answers, memberships, reports | 9.1 |
| `005` | `005_applications.*.sql` | Applications and their history | 6.1 |
| `006` | `006_interest_requests.*.sql` | Interest requests | 6.1 |
| `010` | `010_post_search.*.sql` | Full-text column and embeddings of board posts (follows 006 until 007-009 merge) | 10.1 |

A new revision sets `down_revision` to the previous one and reuses
`migrations.sql.execute_script` for its SQL file. The helper sends the complete file to
PostgreSQL, including semicolons in comments and string literals. The `migrate` image copies
the revisions when it is built, so run `docker compose build migrate` after adding or pulling
a revision.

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
