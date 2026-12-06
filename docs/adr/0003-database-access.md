# ADR-0003: Database access from the backend

## Decision

Use **SQLAlchemy 2.0 (async)** with the **asyncpg** driver to read and write PostgreSQL from the FastAPI backend.

- Tables are created and changed only by reviewed migrations (WBS-14.7 migration plan, WBS-14.3). The application's SQLAlchemy models never create or change tables.
- Every module reads and writes through a **repository**: a small interface with one in-memory version for unit tests and one SQLAlchemy version for the real database.
- One request uses one database session. A service method that changes data runs in one transaction.

| Status | Date | Activity | Owner |
|---|---|---|---|
| Proposed | 2026-11-28 | WBS-5.1, WBS-14.7 (API conventions) | Yavuz (Backend & API Manager) |
| Accepted | 2026-12-05 | WBS-5.1 (review of PR #54) | The team (architecture review: Furkan) |

## Reasons

| Criterion | SQLAlchemy 2.0 async + asyncpg | asyncpg only (raw SQL) | SQLModel |
|---|---|---|---|
| Works with async FastAPI | Yes | Yes | Yes (on SQLAlchemy) |
| Supports pgvector, jsonb, tsvector | Yes (`pgvector` package for vectors) | Yes, by hand | Partly, through SQLAlchemy |
| Raw SQL when a query needs it | Yes (`text()`) | Yes | Yes |
| Maps rows to Python objects | Yes | No: each module writes its own mapping | Yes |
| Maturity and documentation | Very high | High | Medium |

- The team already writes Pydantic models for the API. SQLAlchemy maps database rows; Pydantic checks requests and responses. Keeping them separate means a database change does not change the API by accident.
- Eligibility (WBS-7.1), the AI search (WBS-8.2) and the knowledge search (WBS-10.1) need full-text search and vector search. SQLAlchemy runs these as SQL expressions or as raw SQL when that is clearer.

## Consequences

- `sqlalchemy[asyncio]`, `asyncpg` and `pgvector` are added to `backend/pyproject.toml` in the first pull request that reads the database (the database part of WBS-5.1, after WBS-14.3 is merged).
- Unit tests use the in-memory repositories and never need a database. Database tests are integration tests that run only with `SYNAPSEITU_TEST_POSTGRES=1`, as in WBS-14.3.
- The migration tool follows the WBS-14.7 migration plan: one Alembic revision chain, set up by WBS-14.3, with explicit reviewed SQL for PostgreSQL-specific objects. Until it exists, migrations are the paired `.up.sql` and `.down.sql` files in `backend/migrations/`, and each becomes an Alembic revision when the chain is set up.
- The service writes an opportunity and creates its board in one transaction (WBS-14.7), so the database repository and the board creation of WBS-9.1 share one session.
