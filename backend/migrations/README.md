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
| `007` | `007_university_catalogue.*.sql` | University import sources, catalogue records and import runs | 13.2 |
| `010` | `010_post_search.*.sql` | Full-text column and embeddings of board posts (follows 007; 008-009 of #88 come after it) | 10.1 |

A new revision sets `down_revision` to the previous one and reuses
`migrations.sql.execute_script` for its SQL file. The helper sends the complete file to
PostgreSQL, including semicolons in comments and string literals. The `migrate` image copies
the revisions when it is built, so run `docker compose build migrate` after adding or pulling
a revision.

## Pending shared outbox and notification delivery

Amr confirmed the order on [#174](https://github.com/yalcinfu22/SynapseITU/pull/174):
`010` knowledge search → `008` and `009` credits/allowance (#172) → `011` shared outbox
and notification delivery → `012` authentication. The `011` wrapper points to `009` and stays
in [pending](pending/011_notification_delivery.py) until #172 lands with `009` as the single
dev head. Then move the wrapper into `versions/` and verify the active chain.

The shared outbox is created by `011` and reused by authentication. Apply the numbered migration
before enabling delivery. Downgrading `011` drops the outbox, notification history, receipts and
preferences, so use it on a disposable database for rehearsal.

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

### Backup restore drill (WBS-14.6)

Run against a local or dedicated test Compose database. The drill creates and
removes uniquely named databases. It does not restore over the application DB.

```bash
docker compose up -d --wait db
docker compose build migrate
bash tests/backend/integration/smoke_database_restore.sh
```

For the integrated catalogue and credits chain, add `--rollback 006` to test
rolling back `007` through `009` and re-upgrading before backup. To verify a
trusted custom-format dump from the backup job, use `--backup /path/to/backup.dump`
from a checkout at the matching Alembic head. Record the backup timestamp, source,
expected revision, and command result in the Test Report. Scheduling daily backups
and an uptime monitor requires the deployment environment.
