# Administration integration (WBS-2.2, part of #83)

The review checkout starts at authentication commit `b20d7c6dfb865056339918137d275747618c714a`, which contains dev `257bad85bc4a3971f0659021bf3d124111fb4fe0`. It includes the reviewed settings, user-management and moderation services through `9f0d7e1`. The administration router is available to isolated test apps. The refreshed dev head fb86920 includes a newer shared application entry point. Production composition is pending authentication configuration, database review and migration ordering under #76.

## HTTP and persistence

Construct `create_admin_router(session_factory(engine))` in the test app. Every route uses the shared required-user guard and checks the active Admin role. The actor comes from authenticated request state. The API never accepts a caller-supplied administrator ID for a mutation.

| Requirement | Review API | Database guarantee |
| --- | --- | --- |
| FR-10, FR-16 | `GET /admin/users` combines literal name/email search, role, verification and suspension filters. `after` is the last UUID on the preceding page. | Returns the six management fields, sorted by UUID. Password hashes and credentials stay private. |
| FR-10, FR-12 | `PATCH /admin/users/{user_id}/role` or `/suspension` takes the desired value and a strict Boolean `confirmed`. | Rechecks the actor and compares the target's current access state with the service snapshot. The change and one audit entry commit together. |
| FR-14, FR-12 | `GET /admin/settings` and `PATCH /admin/settings/{key}`. | Strict validation by key, an upsert and an audit append. Missing switches are disabled. Credit parameters use the N-09 defaults. |
| FR-13, FR-16 | `GET /admin/audit-events` and `GET /admin/audit-events/{event_id}`. | Filters combine action, administrator UUID, target reference and a timezone-aware half-open time interval. The last event ID is the next `before` cursor. Descending time and UUID break ties. |

Lists use `items`, default to 50 and permit up to 100 records for user and audit pagination. Audit records store opaque references and time. The draft allows only empty detail objects until an allow-list for individual actions is approved. Database triggers reject UPDATE, DELETE and TRUNCATE. Deploy with a non-owner application role limited to SELECT and INSERT on the audit table. The draft uses an explicit restrictive actor foreign key. A privileged, reviewed erasure/retention design is still needed for anonymizing administrator and target references.

A user-access transaction acquires the PostgreSQL transaction advisory lock `(411, 22)`, then locks the actor and target. Under the repository's READ COMMITTED isolation, a competing mutation sees committed membership and cannot remove the final active administrator. All future account deletion, provisioning and moderation writers that can reduce active Admin membership must share this ordering. Settings writes lock the acting user before updating settings. Suspension calls the authentication repository's `revoke_account_credentials` inside the same transaction as the user change and audit append. Reactivation clears only the suspension timestamp. The role-change confirmation currently covers the submitted action. Binding UI confirmation to a previously displayed account revision remains a frontend/API decision.

## Credit and AI consumers

Use one request- or operation-scoped SQLAlchemy session and pass `SettingsReader(AdminStore(db))` as the read-only policy provider. Supply a fresh session for concurrent operations. Each call reads a fresh settings snapshot. PR #88 at `69eae4868d59f52c503bcc2ebd3e756c93c9f089` supplies the following adapter.

```python
reader = SettingsReader(AdminStore(db))
credits = PostgresCredits(pool, policy_reader=reader)
settings = await credits.settings()
allowance = PostgresAllowance(connection, credits.allowance_policy, credits.balance)
```

`CreditPolicyReader.credit_parameters()` returns the seven integer settings and `cv_adaptor_enabled`. Amr's `PostgresCredits.settings()` uses strict attribute validation. Its `allowance_policy()` supplies the zero-argument async callback required by `PostgresAllowance`. The reader supplies an explicit false switch when the stored value is absent, overriding the credit model's standalone default of true. The draft accepts integers through 2,147,483,647, the technical ceiling of #88's consumer. A boost minimum must be positive. Lower operational ceilings, seed values and revision tracking for reservations remain coordination items. WBS-11.1 owns reservations, quota accounting, reward posting, escrow and settlement.

FR-11 moderation persistence awaits Yavuz's #71 board, post and report adapters, author-history access and the shared notification outbox. FR-15 requires each AI producer to consult `is_on(feature)` before dispatch, plus integrated evidence that a disabled feature makes zero provider calls. Read-only usage aggregation, admin UI and audited manual verification remain pending.

## Disposable database verification

Use an isolated loopback PostgreSQL server and a role allowed to create temporary test databases. Set `DB_PORT`, `POSTGRES_USER` and `POSTGRES_PASSWORD` for that instance. From `backend/` in PowerShell:

```powershell
$env:SYNAPSEITU_TEST_ADMIN_POSTGRES = '1'
uv run --locked --all-groups python -m pytest -q -c pyproject.toml ../tests/backend/integration/test_admin_storage.py
```

Each case creates a randomly named database, loads the identity tables from revision 001, applies the auth and administration drafts, and drops its database. The administration rollback SQL is checked on successful test completion. The credit-consumer test runs when the actual #88 package is available. The separate full-baseline database tests require the team's pgvector environment and its standard opt-in. Neither draft has an Alembic revision.
