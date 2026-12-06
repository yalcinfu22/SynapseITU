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

**Administration adapter contract.** After authorization, open one transaction on one `AsyncSession`. Call `await SqlAuthRepository(db).revoke_account_credentials(target_id, now)` before taking subordinate credential or audit locks. This locks the target user, marks every session family revoked, and invalidates outstanding reset and verification links. In the same transaction set `users.suspended_at` and insert the required admin audit record. A failure in any write must roll back the transaction. Reactivation clears only the suspension flag. It must never clear credential revocation timestamps. Apply the same contract to future password or recovery-address changes. Direct suspension updates that omit the call still have the resurrection gap identified in independent review.

### Routes

| Prepared route | Behavior |
| --- | --- |
| POST `/auth/registrations` | Validate and store a pending registration plus intent, then return 201 with role and pending state. Requires a transaction-bound verification writer. |
| POST `/auth/password-resets` | Accept an email and queue a recovery intent (202). Requires the explicit outbox writer, delivery key and browser policy. |
| POST `/auth/password-resets/complete` | Accept a credential and a new password in the request body. Return 204 on success. A missing, expired, spent or revoked credential receives the same invalid-link response. No session is issued. |
| POST `/auth/sessions` | Check browser request policy and credentials. Return 201 with bearer access credential and hand the refresh credential to the transport. |
| POST `/auth/sessions/refresh` | Check browser request policy, rotate once and return 200 with the replacement access credential. |
| DELETE `/auth/sessions/current` | Check browser request policy, revoke with the current refresh credential and clear it on success (204). |

Session responses use `Cache-Control: no-store`. Authentication errors use the shared ADR-0004 envelope. The production entry point leaves the authentication routers unmounted. The browser policy below is implemented for isolated review. Deployment approval, signed-in pages, email delivery, account deletion and the shared outbox worker remain pending.

### Browser transport for review

| Boundary | Provisional policy |
| --- | --- |
| Production origin | Configure one canonical HTTPS origin for UI and API. Every auth write checks the ASGI scheme, exact Host and exactly one matching Origin. Trust forwarded scheme information only at an approved proxy. The browser session client requires a secure context, Web Locks and a matching API base. |
| CSRF | Login, rotation, logout, registration and both reset actions require the non-simple header `X-Synapse-Request: browser` in addition to the exact Origin. Browser forms cannot set the header. Production needs no cross-origin credential permission. A rejected origin or marker causes no credential mutation. |
| Access | Create one `createBrowserSession()` instance per UI. Access tokens live in its closure and disappear on reload. Authenticated reads use bearer authorization, omit cookies, reject redirects, and send only to the configured API origin. The shared eligibility API client retains its existing behavior. |
| Refresh | The browser receives a session cookie named `__Host-synapse-refresh`, with Secure, HttpOnly, SameSite=Strict, Path=/ and no Domain. The host prefix prevents subdomain cookie injection and requires root scope. Login uses the existing cookie to retire its previous family. Refresh and logout use it together with the expected family ID. The database enforces the absolute session expiry. |
| Clearing and concurrency | Successful logout and password reset expire the cookie with matching attributes. Trusted terminal credential denials clear it. A transient failure leaves the cookie available for an explicit retry. Failed logout is not proof of revocation. Session-changing browser calls share an origin-scoped Web Lock across tabs. A completed rotation supersedes other tabs' old access tokens. A denied bearer read discards the matching in-memory token. |
| Exposure | The client sends passwords and recovery credentials in request bodies. Auth handlers reject query strings. The worker/UI handoff must keep recovery codes out of URLs, history and referrers. Disable body, Authorization and Cookie capture at the proxy and in tracing. HttpOnly protects refresh-cookie reads; an XSS in the trusted UI could still make authenticated requests. |

**Account switching.** One origin-wide Web Lock orders cookie changes. Login signs the browser out of its previous family before checking the new credentials. A failed switch can therefore require login again. Other devices retain their sessions. Ordinary logout still follows the separately reviewed logout policy. Successful recovery revokes all sessions for the recovered account and clears the browser cookie.

Each access response also carries a non-authorizing session family ID. Shared local storage holds only that ID and a random change marker. Session storage pins the ID for that tab across reloads. Neither value authorizes a request. A fresh tab or a tab pinned to another family must explicitly call `resume()` after a user chooses to continue. Ordinary refresh and logout send the expected ID in `X-Synapse-Session`. A mismatched family receives 409 before rotation or revocation. Never automatically retry a mismatch as a new identity.

Supply `onInvalidate` to synchronously clear private views and cached user data. Storage changes invalidate access even on same-family rotation because the prior JTI is superseded. Focus, page restoration, visibility changes and reads recheck the marker if an event was missed. Reads also check it after receiving data. The frontend must wire this callback before displaying protected pages. No browser message or storage entry carries credentials or account attributes.

**Loopback development.** Compose advertises the UI on `http://localhost:3000` and the API on `http://localhost:8000`. In an isolated development app only, use `CookieTransport("http://localhost:3000", local_development=True)` and the frontend's matching explicit option. The HTTP-only exception uses a different cookie name and Path=/auth/sessions. Cookies share a host across ports, so use a trusted local browser profile. The split origins require credentialed CORS with only that UI origin, GET/POST/DELETE and the Authorization, Content-Type, X-Synapse-Request and X-Synapse-Session headers. The local integration test exercises this preflight. The shared app has no new CORS or router configuration.

**Recovery exposure decisions.** Provision the independent recovery key to the issuer and worker through secret management. Agree on coordinated rotation, invalidation after compromise and worker retry evidence. The current policy permits mailbox recovery while suspended and preserves the suspension through password replacement. Reinstatement remains an admin action. Matching 202 responses and nonce-only jobs do not establish timing equivalence: known addresses cause a row lock and insert. Before enabling requests, measure both paths under contention and agree per-source and normalized-recipient throttling, queue limits and privacy-safe metrics. Apply limits consistently regardless of account existence.

**University import authorization (#63, #80).** `test_university_import_runs_checks_live_admin_identity` mounts Amr's actual router with the shared required-user guard and a synthetic read connection. The same signed access token receives 200 for an active admin, 403 under suspension or after role removal, and 401 after session revocation. The test verifies the signature and expiry and checks the import query ran only once. It skips explicitly when the importer package is absent. Deployment composition and real PostgreSQL import queries still require joint integration.

## Verification delivery handoff (WBS-1.1 and WBS-1.2)

Najib owns registration, token storage and the shared SMTP adapter. Ahmed Said owns the verification lifecycle, allow-list decisions, message content and job retries. Registration already writes the pending account and a user-ID-only delivery intent in one transaction. Roll back both on failure. A committed outbox job starts processing afterward.

A worker can use the following transaction boundaries. The first transaction rechecks the pending, unsuspended account and binds a new 24-hour credential to the current normalized mailbox. Send only after commit. The example shows one attempt. The durable worker must coordinate deduplication and replacement of credentials on retry, including process failure between commit and SMTP acknowledgement. Never store the raw credential in a generic job payload.

```python
token = generate_opaque_token()
async with sessions.begin() as db:
    store = VerificationStore(db)
    email = await store.pending_recipient(user_id)
    if email is None or not await store.record_issued_token(user_id, email, token):
        return
await mailer.send(email, subject, render_message(user_id, token))
```

For redemption, call `await VerificationStore(db).consume_and_verify(user_id, token)` inside a caller-owned transaction. The user ID is a public correlation value. The proof binds the account, current mailbox and raw opaque credential. The store locks the user first, validates the live digest with purpose `verify`, then locks the exact current `institution_domains` mapping. Consumption, `verified_at` and the authoritative institution ID are written together. A spent, expired, revoked or mismatched credential yields `invalid`. Missing domain approval yields `domain_not_allowed` and leaves the account pending. Ahmed owns the outward response and manual-review handoff. Address-change and suspension adapters must invoke the credential-revocation contract above in their own transactions. It also revokes outstanding verification proofs so restored addresses and reactivation cannot revive old links.

There is no general verification setter. Manual approval requires a separate admin-authorized transaction that checks the current case, locks the target and records the decision, verification update and required admin audit event together. Until the audited adapter exists, manual approval stays unavailable.

**SMTP.** Inject a `Mailer` exposing `await send(to, subject, text)`. Configure `SmtpConfig(host, port, sender, security, username, password, timeout)` explicitly. Production uses verified implicit TLS (`tls`) or mandatory STARTTLS (`starttls`) before authentication and delivery. Use secret management for credentials. The isolated Compose profile uses `mailpit:1025` with `security="mailpit"` and no credentials. Compose publishes only its web UI. Tests inject synthetic SMTP connections. The adapter runs at most four blocking operations off the event loop, bounds socket waits and caller wait, emits sanitized delivery errors and performs no retry. An uncertain acknowledgement can mean delivery occurred. Ahmed's worker owns retry accounting (up to three retries under NFR-18), terminal handling and private evidence. Agree on recovery from uncertain delivery before enabling either mail flow.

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
