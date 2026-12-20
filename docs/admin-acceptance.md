# Administration acceptance (FR-14 / FR-16)

The PostgreSQL suite applies the current Alembic head and signs synthetic accounts
in through the mounted session API. Settings changes go through the authenticated admin
API while the same application is running.

- Board posts, upvotes, accepted answers and qualifying profile updates use the new reward
  amounts for new events. A higher boost minimum applies to new holds while the original
  hold remains retryable and refundable at its original amount.
- The mounted allowance read and the PostgreSQL reservation adapters use the new limit and
  paid-run quote. Existing quota reservations remain settleable or releasable. Existing
  paid holds settle or refund their recorded cost even after the quote or switch changes.
- Rejected settings and unauthorized writes leave persisted settings, audit, quota and
  ledger rows unchanged. An authorized settings audit entry is readable through the API
  and matches the persisted record.

## Pending cross-module acceptance

These scenarios require the corresponding integrations to land. They are outside this
suite's coverage.

| Dependency | Scenario to verify on the integrated deployment |
| --- | --- |
| #176 moderation | Seed a report, resolve it as an active admin, and verify the visibility and audit outcome and intended recipient inbox. Repeat as a non-admin and confirm zero effects. |
| #189 CV Adaptor | Exercise the mounted workflow with an ordinary run and a confirmed paid run. Change price or switch while a run is reserved, then check the persisted result, refund and ownership boundaries. This suite covers the credit adapters only. |
| #213 university imports | Check admin-only recent runs and failed-source detail against real import history. |
| #218 manual verification | Exercise exhausted delivery, authorized approval and denial, and stale or unauthorized decisions against the live auth runtime. Check account, token and audit state together. |
| #220 AI usage | After Ahmed confirms and wires the reporting source, verify live count-only aggregates and admin-only access through the dashboard. |
| #222 feature switches | Change persisted switches through Administration and verify provider admission and non-AI fallbacks on the integrated runtime. |
