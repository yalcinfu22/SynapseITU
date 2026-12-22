# UC-18: administrator failure notices

After a scheduled or one-off run transitions from running to partial/failed, a
database trigger records one outbox intent per active administrator in the same
transaction as the report. It carries only recipient/run UUIDs. Succeeded runs
produce no notice; interrupted runs marked failed on recovery do. No historical
backfill is performed. The importer and its record/retry semantics are unchanged.

Run normal `alembic upgrade head` before deploying the new backend. A bounded,
lifespan-managed worker processes only the new topic through the shared fenced
outbox, alongside the existing producer/worker topics. Existing retry,
deduplication, preference and recipient-deletion semantics are preserved.
An administrator demoted before delivery is skipped; previously delivered
import notices are hidden after demotion. The bilingual inbox links to the
existing admin-only report, which rechecks authorization. Administrators may
disable this notification category through preferences.

The migration follows `allowance_reservation_lease`; recheck the single Alembic head
against any competing migrations before merging. Downgrade removes only this
topic's notices, receipts and preferences.

Acceptance: run the disposable PostgreSQL test
`tests/backend/integration/test_university_import_failure_notices.py` with
`SYNAPSEITU_TEST_POSTGRES=1`, then fail one source on the local demo and verify
the admin inbox, the selected report, and continued successful sources.
Live provider acceptance remains separate.
