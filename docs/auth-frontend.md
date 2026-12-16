# Authentication frontend integration

AuthProvider supplies the existing WBS-14.4 shell with the live role and account state. Auth forms and feedback use the shared Turkish/English language provider and each route exposes one focusable main-content target. The feature routes use the reviewed session API contract.

## Pages and requirements

| Route | Behavior and coverage |
| --- | --- |
| /register | FR-01, US-01. Student and owner only, institutional email, name and exact password input with 10 Unicode code points minimum. Browser required/email validation precedes submission; backend ASCII mailbox/domain and printable-name validation remains authoritative. |
| /login | FR-05. Safe credential and suspended-account errors. Explicit account switching retires the prior browser session through the preserved transport. |
| /forgot-password | FR-07, US-03. Same acknowledgement for known and unknown addresses. No delivery assertion. |
| /reset-password | FR-07. An emailed link carries the credential in a URL fragment, which the parser-time script removes before hydration. It stays in component memory until submission. Manual entry remains a fallback. Password policy and session revocation remain server operations. |
| /account | FR-03, FR-06. Authoritative role and verification guidance, explicit tab resume, logout and existing opportunity destinations. |
| /most-fitting | Hide protected children during restoration and deny access without a verified student identity. No posting, application or interest UI exists in this baseline. Those consumers must also apply FR-03 when integrated. |

GET /auth/sessions/me is provided by the authentication persistence unit. It belongs to the existing unmounted session router, uses the shared live-user guard and returns only CurrentUser with no-store. It is a necessary extension because the access JWT deliberately contains no role or verification claims. No verification or resend endpoint is added.

## Session and deployment

One AuthProvider owns the reviewed BrowserSession per UI. Access credentials remain in that instance. Shared storage contains only the reviewed session identity and random invalidation marker. Passwords and reset credentials exist only in form memory until submission. Storage/focus checks and Web Locks preserve explicit cross-tab joining. A failed authenticated identity read clears the view. Restoration runs on entry and at ten-minute intervals. Same-session rotation retains the shared account marker and other tabs' access state. Generation checks discard identity reads after account invalidation. Terminal failures clear local state; transient refresh failures discard the uncertain access credential without retiring a previously established identity. Account switching still requires an explicit join.

For isolated development, set NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT=true and NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 and use next dev on http://localhost:3000. Production requires reviewed same-origin HTTPS and defaults to unavailable when the base URL or browser capabilities fail the existing transport checks. The shared production app still mounts no auth routes.

Most Fitting uses session.runAiSearch with bearer authentication and never replays a POST. The page owns the single route guard, including the localized login, verification and forbidden states. A transient pre-submit refresh failure leaves the established identity intact and requires the student to choose Run again. A transient periodic refresh preserves the displayed result and does not start another run.

The specific ai_search_request_already_claimed response is a compatibility case for #88. Current dev does not emit that code. The client handles generic conflicts separately. An in-flight search may finish after navigation, but the retired page discards its result and does not write it to tab storage. A later visit follows the normal entry rules. The 150-second transport timeout allows the configured embedding and ranking sequence to finish. MC-04's 20-second p95 remains a separate performance target.

Student sign-in lands at /search. The eligibility module owns the authenticated eligibility GET handoff, which stays outside this PR.

## Reproducing browser checks

The browser harness is preserved in a separate review patch. Its scripts use tests/frontend when the harness patch is applied and are excluded from normal Vitest discovery. Start a fresh loopback PostgreSQL database with pgvector. Set SYNAPSEITU_BROWSER_DATABASE_URL to its URL, set PYTHONPATH=backend and run:

```sh
backend/.venv/Scripts/python -m uvicorn auth-backend:app --app-dir tests/frontend --host 127.0.0.1 --port 8000
```

The fixture requires a freshly created loopback database named synapseitu_browser_<32 lowercase hex identity>, user review, matching SYNAPSEITU_BROWSER_FIXTURE_ID and a provisioned browser_fixture_identity table containing exactly that identity. Initialization refuses pre-existing application tables. Identity checking, draft DDL and synthetic seeding share one transaction. The private control checks the same marker before reading recovery jobs and within the transaction that expires sessions. Never point it at an existing database. Start the frontend with the local environment above. Set SYNAPSEITU_PLAYWRIGHT to the path of an existing installed @playwright/test module and SYNAPSEITU_EVIDENCE to an external output directory, then execute:

```sh
node tests/frontend/auth-browser.cjs
```

The fixture control helper reads a synthetic recovery credential through a private process pipe and expires only this fixture's sessions. It is never mounted as an HTTP API. Browser tests send no email. Stop the two test servers and disposable PostgreSQL after testing.

## Remaining integration decisions

Active migration placement, production routing, configured origins and abuse controls require review. Ahmed owns verification lifecycle, delivery and resend identity. Mail workers and uncertain acknowledgement reconciliation remain pending. The existing provisional seven-day refresh policy and all-session logout remain team decisions. NFR-03 authorization is always enforced by the backend.

## AI usage

OpenAI Codex gpt-6.1-sol drafted frontend components, the guarded identity read, fixtures, tests and documentation. Tests were added after the initial page implementation; no test-first result is claimed. Initial fixture startup exposed a missing synthetic user UUID and was corrected. Human review time and token usage are not recorded. Independent review remains pending.

## Reviewed correction contracts

The mail worker reconstructs the existing 43-character opaque credential with PasswordRecovery.prepare_delivery, then builds exactly:

```text
https://<approved-ui-authority>/reset-password#token=<opaque-credential>
```

Use a configured approved HTTPS authority, never an incoming Host header or arbitrary return URL. Do not log the link, credential or mail body. Disable email link tracking/rewriting and analytics on this flow. It must remain a fragment through the mail channel; no query-string credential or redirect through a tracking service is allowed. The worker still owns delivery and uncertainty reconciliation. Live email delivery has not been tested.

On direct navigation the reset page strips the fragment with history.replaceState during parsing before application scripts hydrate, validates a sole token field and passes the credential through an ephemeral window property into a component ref, then deletes the property. The page emits no-referrer metadata. The form sends it only in the explicit reset-completion POST body. Opening the page issues no consumption request. Navigating away or reloading after extraction loses the credential, so the user must reopen the original email link or use the fallback. Never add third-party scripts that can observe the credential before extraction. A future CSP must explicitly accommodate this early extractor without broad unsafe-inline permissions.

The login form uses the identity returned by /auth/sessions/me and automatically performs a full document navigation to /search for students. Owner and administrator home pages are absent, so /account is the temporary destination. Successful logout navigates to /login. This preserves the pinned session identity across the document change while keeping access credentials in memory.

The historical HTTPS harness uses an isolated loopback proxy and a temporary certificate. The mounted-service rehearsal uses disposable PostgreSQL and the explicit HTTP development gate. Production still requires reviewed same-origin HTTPS and deployment configuration.

WBS-16.5 correction disclosure: OpenAI Codex gpt-6.1-sol updated recovery, navigation, synchronization, tests, safety guards and documentation. Tests exposed obsolete same-session invalidation assertions, a reused Response test double and browser label ambiguity after adding visibility buttons; these were corrected. The initial synchronous link-state effect triggered lint and was corrected. Final production screenshots use the revised forms. Human review time and token usage are not recorded.

## Latest-JTI cross-tab correction

The PostgreSQL repository replaces auth_sessions.access_jti on each refresh and only accepts the current JTI. BrowserSession.get now takes the same browser Web Lock used by cookie rotation and holds it through the protected response read. If the first GET returns 401, it verifies the unchanged shared marker and pinned session, rotates once without nesting the lock, then retries that GET once. The marker and UI identity remain stable during ordinary same-session recovery. A second 401 clears the session marker; a forbidden read clears local state without rotating. A failed rotation clears local access; terminal 401/409 responses also invalidate the shared selection. A transient network/timeout/429/5xx failure retains the existing UI identity and cached AI result, does not dispatch an AI POST, and permits an explicit Run again to attempt a fresh credential. The periodic refresh does not remount the AI page. No credential is shared with other tabs.

The shared transport applies a 15-second timeout to API calls. The lock intentionally serializes protected reads with rotation and account changes, trading parallelism for compatibility with the single current JTI. Alternating tabs may each need one rotation. This policy assumes GET endpoints have no mutation side effects. Registration, reset completion, logout and other mutations are never automatically replayed. Revocation, role and suspension remain authoritative backend checks. A queued read rechecks the marker before making any request, and every returned response is fenced again against account invalidation.

The stateful transport test double replaces its accepted JTI on every rotation. It covers alternating and simultaneous tab reads, ordinary background rotation, updated role data, account switching, revocation, 401/403/503 rotation failures and a persistent 401 after the one retry. The earlier constant-token mocks remain protocol tests and do not establish PostgreSQL integration. No new real PostgreSQL/browser run was attempted because the previous automatic approval rejection remains unresolved.

Recovery mail contract is unchanged: the worker uses PasswordRecovery.prepare_delivery, places the existing opaque credential only in /reset-password#token=<credential> at the approved HTTPS UI authority, and leaves consumption to the explicit completion POST. This correction changes no recovery page, credential derivation or email worker.

WBS-16.5 latest correction: OpenAI Codex gpt-6.1-sol updated BrowserSession, added the stateful latest-JTI tests and documented the retry/serialization policy. Earlier tests incorrectly assumed a rotation could leave an old JTI usable. Tests now distinguish protocol behavior from the actual single-JTI model. Human review time and token usage are not recorded.
