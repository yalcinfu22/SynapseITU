# Authentication integration review (WBS-1.1, part of #76)

## Decisions and exposure

| Area | Binding requirement or accepted decision | Local implementation and decision still needed |
| --- | --- | --- |
| Registration | FR-01–04, UC-01, US-01/04. Create an unverified account, store Argon2id, arrange verification. Domain proof belongs to WBS-1.2. | Insert into baseline `users` and call an explicitly supplied durable-intent writer on the same database session. No production writer or public registration route is configured. Agree on the outbox contract, issuance and delivery with Ahmed Said. The worker owns bounded retries (NFR-18), outside this transaction. |
| Identity and authorization | FR-05/08, NFR-02/03/19. Generic credential errors, suspension enforcement and authoritative roles. ADR-0003/0004 are accepted. | Valid logins create a family. Every bearer lookup checks the signed subject and current database JTI, family expiry/revocation, role, verification and suspension. The existing required/optional guards retain their suspended-user behavior. Resource owners enforce write permissions including verified status. |
| Lifetime and binding | FR-05/06 and NFR-01 require rotating refresh credentials and access JWTs valid at most 15 minutes. | Keep #80's strict JWT claims. Store **one current access JTI per session**, so a successful refresh immediately supersedes the prior access JWT. Provisional absolute session lifetime is seven days. Refresh cannot extend it. Review both choices. |
| Logout | Main FR-06 and US-02 require token revocation. Analysis FR-06 and UC-02 explicitly end all sessions. | Default to all sessions on presentation of a current refresh credential, including after access expiry. `SessionPolicy.logout_all=False` selects current-session logout for comparison. A stale credential can revoke only its own family. Confirm ordinary logout scope. FR-07/US-03 require all sessions to end on password change; recovery always revokes all sessions regardless of the ordinary logout policy. |
| Persistence | ADR-0003 requires async SQLAlchemy/asyncpg, reviewed migrations and transactional writes. | Draft [forward](database-design/drafts/auth-sessions.up.sql) and [rollback](database-design/drafts/auth-sessions.down.sql) SQL add a session table and logical auth tokens. The SQL depends on baseline users. Amr and Yavuz must confirm placement alongside #68/#63, outbox ownership, and retention of spent digests through family expiry. No permanent revision is allocated. |
| Browser boundary | NFR-04 requires HTTPS and external secrets. ADR-0004 defines errors and current-user guards. | `create_app` accepts an explicit signing config and database URL for bearer resolution. Missing configuration permits anonymous requests and fails closed on credentials. Session and registration routers are unmounted. A browser transport and verification writer have to be supplied explicitly. |

## Transactions and credentials

Login reads a credential, releases the connection during Argon2id work, then locks and rechecks the account and stored hash before issuing a session. Unknown identities use one dummy verification at the same work factor. Registration, login and recovery share two hash-worker slots per backend process. Saturation returns 503 and cancellation retains the slot until work finishes. Confirm worker budgets, per-client login throttling and HTTP body limits before exposure.

Registration relies on the database's unique normalized email. An email conflict maps to 409. An intent-write database failure rolls back the account as well. The injected writer receives the user ID and the same transaction. It must insert a durable intent, leave commit to its caller and never send mail or put a verification credential in the payload.

Refresh and logout lock the user before the session and refresh row under PostgreSQL READ COMMITTED. A fresh statement after acquiring the user lock observes prior consumption. Success consumes the digest, replaces the access JTI and inserts a fresh digest in one commit. Concurrent reuse or an expired credential revokes the whole family before the denial is returned. A suspension also denies refresh and revokes that family. Successful ordinary logout revokes the configured scope. Future password-change and suspension writers must use the same user-first order and revoke sessions transactionally where required. Reinstatement must not resurrect pre-suspension sessions. An identity lookup authorizes at its read instant; sensitive writes that need a stronger boundary must recheck authorization in their own transaction.

The database holds SHA-256 lookup digests of high-entropy opaque refresh tokens. Raw credentials belong only at the delivery boundary. Disable SQL result/debug logging and Authorization, Cookie, request and response body capture in deployed tracing. SQL bind parameters are hidden on the shared engine.

## Isolated API contracts

### Password recovery and suspension (FR-07, US-03)

The reset request returns an empty 202 for known, unknown and malformed address strings. The request transaction inserts a reset digest only for a matching normalized identity and queues the same nonce-only intent in every case. The shared outbox writer must use the supplied SQLAlchemy session and leave commit to the caller. Delivery happens after commit. A failed outbox insert rolls back the digest. Before exposure, agree on per-source and per-recipient abuse limits, queue capacity and timing measurements under contention.

**Proposed delivery contract.** The issuer and trusted worker share a dedicated, randomly generated secret of at least 32 bytes, provisioned separately from the JWT key. A domain-separated HMAC-SHA-256 of the random nonce digest produces the opaque credential. Only its SHA-256 lookup digest enters `auth_tokens`. A worker retry can reconstruct the same link without retaining a bearer credential, email address or password in the outbox. `prepare_delivery` returns a private recipient and token only for a live reset row. A missing or obsolete row ends the job. Use an approved HTTPS origin for links and exclude credentials from logs, tracing, analytics and referrers. Agree on key rollout and delivery-failure handling before mounting. Changing the worker key prevents regeneration of old queued links. It does not revoke previously delivered links.

The 30-minute lifetime starts at issue and retries never extend it. Redemption checks the digest and purpose before spending Argon2id capacity, hashes outside the database transaction, then locks the user and conditionally consumes the still-live row. Consumption, password replacement, revocation of every session and invalidation of all sibling reset credentials commit together. A password reset leaves account verification and suspension flags intact. Refresh takes the same user lock. A refresh that commits first has its successor revoked by the reset. A refresh that obtains the lock after the reset sees a revoked family.

**Administration adapter contract.** After authorization, open one transaction on one `AsyncSession`. Call `await SqlAuthRepository(db).revoke_account_credentials(target_id, now)` before taking subordinate credential or audit locks. This locks the target user, marks every session family revoked, and invalidates outstanding reset links. In the same transaction set `users.suspended_at` and insert the required admin audit record. A failure in any write must roll back the transaction. Reactivation clears only the suspension flag. It must never clear credential revocation timestamps. Apply the same contract to future password or recovery-address changes. Direct suspension updates that omit the call still have the resurrection gap identified in independent review.

### Routes

| Prepared route | Behavior |
| --- | --- |
| POST `/auth/registrations` | Validate and store a pending registration plus intent, then return 201 with role and pending state. Requires a transaction-bound verification writer. |
| POST `/auth/password-resets` | Accept an email and queue a recovery intent (202). Requires the explicit outbox writer, delivery key and browser policy. |
| POST `/auth/password-resets/complete` | Accept a credential and a new password in the request body. Return 204 on success. A missing, expired, spent or revoked credential receives the same invalid-link response. No session is issued. |
| POST `/auth/sessions` | Check browser request policy and credentials. Return 201 with bearer access credential and hand the refresh credential to the transport. |
| POST `/auth/sessions/refresh` | Check browser request policy, rotate once and return 200 with the replacement access credential. |
| DELETE `/auth/sessions/current` | Check browser request policy, revoke with the current refresh credential and clear it on success (204). |

Session responses use `Cache-Control: no-store`. Authentication errors use the shared ADR-0004 envelope. No router is mounted by the production entry point. There is no production in-memory repository or default browser transport. Before mounting, agree on same-origin HTTPS, access tokens in memory, Secure/HttpOnly refresh cookies, SameSite/path, CSRF and Origin validation for credential-changing requests (including login), explicit CORS origins if necessary, and credential clearing on terminal failure. A delivery failure after rotation requires a new login. The signed-in frontend, email delivery, account deletion and real outbox worker remain pending.

## Verification

The lifecycle and isolated HTTP tests in `tests/backend/unit/test_auth_lifecycle.py` exercise the shared guards and service policies. `tests/backend/integration/test_auth_storage.py` is opt-in with `SYNAPSEITU_TEST_POSTGRES=1` against the documented loopback Compose PostgreSQL environment. It uses disposable databases and draft up/down SQL, with a test intent table in place of the future shared outbox. It covers competing registrations and refreshes, rollback, authoritative identity and persisted revocation. Production acceptance still needs the real outbox writer, PostgreSQL evidence and reviewed transport.

### Run the PostgreSQL authentication tests

From the worktree root in a fresh PowerShell with Docker Compose, Python 3.13 and uv available, choose a free loopback port. This starts only pgvector PostgreSQL in a new Compose project. Each test creates and drops its own randomly named database, applies the real baseline and the draft session SQL, and uses test-only outbox tables. The recovery cases cover both lock orders for refresh versus reset, competing resets, rollback after a failed write, and suspension followed by reactivation.

```powershell
$project = 'synapseitu-auth-test-' + [guid]::NewGuid().ToString('N')
$env:DB_PORT = '55432'
$env:POSTGRES_DB = 'synapseitu_test'
$env:POSTGRES_USER = 'synapseitu_test'
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:SYNAPSEITU_TEST_POSTGRES = '1'
docker compose -p $project up -d --wait db
if ($LASTEXITCODE) { throw 'Test database startup failed' }
Push-Location backend
try {
    uv run --locked --all-groups python -m pytest -q -rs -c pyproject.toml ../tests/backend/integration/test_auth_storage.py
    if ($LASTEXITCODE) { throw 'Authentication database tests failed' }
} finally {
    Pop-Location
    docker compose -p $project down
}
```

Check that pytest reports zero skips and retain the output as review evidence. Compose teardown keeps the isolated project volume.
