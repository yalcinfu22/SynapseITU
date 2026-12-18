# Discovery frontend (WBS-8.3)

## 1. Scope

This contribution implements the independent "Also interesting"
section of the Most Fitting page against the Discovery backend
contract in PR #126.

Backend baseline:

`83964d0b20f96e79ef44650d8a7313568dd5cf1d`

The frontend contribution is deliberately separate from the backend
review. It does not activate Discovery in production or resolve O12.

Relevant references:

- Issue #125: WBS-8.3 Discovery.
- Issue #101: WBS-14.4 shared UI and bilingual presentation.
- PR #126: Discovery backend.
- PR #53: draft Design Specification, including UI-04 and O12.
- FR-40, FR-41, FR-42: Discovery matching and presentation.
- FR-59: existing main AI-search lifecycle.
- MC-08, MC-09, MC-11: responsive, accessible and bilingual UI.

## 2. Component architecture

The existing Most Fitting page mounts one independent
`DiscoverySection` child.

The existing main AI-search implementation, cache, run key generation,
allowance behavior and rerun handling are not rewritten.

New frontend modules:

| Module | Responsibility |
| --- | --- |
| `src/lib/discovery-transport.tsx` | Integration-owned capability context |
| `src/lib/discovery.ts` | Request construction and response validation |
| `src/i18n/resources/discovery.ts` | English and Turkish UI resources |
| `src/components/discovery/discovery-section.tsx` | Presentation and request lifecycle |

The default context contains no Discovery capability. The application
does not mount a synthetic or production capability provider.

Without a capability, the section is hidden and no Discovery request
is sent.

## 3. Request contract

Discovery operations are initiated explicitly by the user.

| Action | Method and path | Body |
| --- | --- | --- |
| Search with CV summary | POST `/discovery/search` | `{"limit":10}` |
| Discover by interests | POST `/discovery/interests` | No body |

The frontend supplies an abort signal, requests no-store caching and
rejects redirects through its request initialization.

The integration-owned transport must honor these restrictions.
Non-success HTTP responses use the shared ApiRequestError contract.
HTTP 401, HTTP 403 and HTTP 409/browser_session_changed retire the
Discovery authorization context without offering automatic retry.
Other errors remain localized and retryable only by explicit action.

No student ID, CV text, interest text or access token is constructed
by the Discovery section.

The existing API client is not used as an implicit Discovery
destination. Authentication, routing and trusted identity transport
remain O12 integration responsibilities.

Both current UI operations permit at most ten returned items. The
general response decoder retains the backend's maximum of twenty.

## 4. Response handling

The frontend validates all required response and item fields
before rendering results. Additive unknown fields are discarded
through explicit projections onto the recognized response contract.

Validation covers:

- Recognized outcomes and matching modes.
- Consistency between outcome, mode, coverage and item count.
- Boolean degraded-coverage indicator.
- Request-specific result count and duplicate opportunity IDs.
- Canonical UUID-based internal opportunity links.
- Open, closed and archived publication statuses.
- Bounded, nonempty public title and institution strings.
- Calendar-valid deadlines, including leap-year handling.

Missing or malformed recognized fields, draft statuses and unsafe
or mismatched links produce a localized unavailable state.

Unknown fields are not rendered or retained in the decoded result.
This does not remove the backend's responsibility to minimize the
actual response payload; raw network responses reach the browser.

React renders public result text as text, not injected HTML.

The section is not an eligibility determination. Closed and archived
published opportunities remain visible.

## 5. Presentation and bilingual behavior

The section reuses the shared LanguageProvider and UI components.

Supported presentation states:

- Idle with explicit search controls.
- Loading with both search actions disabled.
- Successful semantic or keyword results.
- No matches.
- No ready CV summary.
- No interests.
- Degraded catalogue coverage, including degraded empty results.
- Sanitized unavailable state with explicit retry.
- Hidden state after switch_off or authorization denial.

Missing source states link to the profile route.

Language switching translates existing UI state without issuing
another Discovery request or main AI-search run.

Opportunity titles and institutions are source data and are not
automatically translated.

Canonical detail links are displayed without prefetching. Actual
navigation and authorization on the destination routes require
integrated opportunity and profile implementations.

## 6. Lifecycle and resource boundaries

A synchronous pending-request guard prevents overlapping Discovery
actions within an active section.

A provisional 30-second UI waiting budget prevents the section from
waiting indefinitely for an unsettled transport promise.

At timeout, the current request is retired, cancellation is signaled
and a generic unavailable state is presented. Retry requires explicit
user action.

The UI-facing promise also settles if the transport ignores its abort
signal. Late success or failure cannot overwrite a newer result.

The budget is not an approved performance acceptance threshold and
does not guarantee cancellation of backend processing already admitted.

Each capability carries a non-secret session-generation key.
Replacing or withdrawing the capability retires the previous section,
aborts pending work and clears completed results.

The integration owner must provide a fresh generation when the
authorization context changes. The capability is an interface, not an
authentication or authorization mechanism.

Discovery results are kept in component state, not localStorage or
sessionStorage. The existing main AI-search cache is preserved.

Before a focused control becomes unavailable, focus moves to the
section heading. When the focused section is removed, focus returns
to the existing main-content landmark. Focus outside Discovery is
not deliberately moved by this recovery logic.

## 7. Test-first evidence (December 11, 2026)

The two original test suites were preserved during implementation
and hardening.

| Cycle | Initial evidence | Corrected evidence |
| --- | --- | --- |
| Existing frontend baseline | 66 passed | Preserved |
| Discovery functional suite | 22 failed, 1 passed | 23 passed |
| Discovery hardening suite | 13 failed, 19 passed | 32 passed |

Total new Discovery cases: 55.

This comprises 35 reproduced behavioral failures corrected and 20
initially passing controls preserved.

Hardening corrections addressed:

- Unbounded client waiting and late settlement.
- Impossible calendar deadlines.
- Responses exceeding the current ten-item request limit.
- Lost keyboard focus when the section is retired or hidden.

Final Windows verification:

| Verification | Observed result |
| --- | --- |
| Discovery functional regression | 23 passed, 3.51 s |
| Discovery hardening regression | 32 passed, 3.44 s |
| Existing Most Fitting regression | 19 passed, 2.90 s |
| Complete frontend regression | 121 passed, 11 files, 7.75 s |
| ESLint | Passed |
| TypeScript before build | Passed |
| Production build | Passed |
| TypeScript after build | Passed |

The focused reruns are subsets of the complete 121-case regression,
not additional distinct test cases.

## 8. Real-browser acceptance

The implementation was copied into a disposable snapshot and all seven
changed source/test files were verified against the original worktree.

Tooling:

- Playwright 1.58.2.
- Chromium for Testing 145.0.7632.6.
- axe-core 4.10.3.

The synthetic transport fixture existed only in that snapshot.

The actual default Most Fitting page and the capability-enabled
synthetic fixture were both exercised using Chromium.

34 browser checks passed: 17 at each viewport.

| Viewport | Language | Overflow | Axe passes | Incomplete | Violations |
| --- | --- | --- | --- | --- | --- |
| 375 px | EN | None | 15 | 0 | 0 |
| 375 px | TR | None | 15 | 0 | 0 |
| 1366 px | EN | None | 15 | 0 | 0 |
| 1366 px | TR | None | 15 | 0 | 0 |

The axe audits targeted the Discovery region using WCAG 2.0 and 2.1
A/AA rule tags. The 60 rule-pass observations are across four audits,
not 60 distinct accessibility rules.

For each viewport:

- Two page openings produced exactly two main AI-search requests.
- Six explicitly initiated Discovery operations produced six requests.
- No automatic Discovery request occurred.
- Language changes did not replay either search.
- Service failure and explicit retry remained independent.
- Session replacement, withdrawal, switch_off and HTTP 403 restored
  focus and removed the appropriate results or section.
- No browser-storage entries, external HTTP requests or uncaught page
  errors were observed in the synthetic browser harness.

The browser harness used a development server. The production image
was separately verified through a runtime smoke test.

Four screenshots, the raw axe-results.json and server logs were
retained outside the repository. No visual inspection of the
screenshots is claimed here.

This evidence supports responsive, keyboard and bilingual acceptance
of the tested states. It is not a Lighthouse score, a full manual
accessibility assessment or system-wide MC-09/MC-11 acceptance.

## 9. Shared browser verification

The historical December 11 browser evidence in Section 8 belongs to
the original contribution, not the synchronized authentication
implementation.

The obsolete standalone harness and synthetic route template have
been retired from the current tree. They remain recoverable from
Git commit 814cbc6d5c4bcb08567a05f05e12f505f314d2fe.

The current smoke tests use the repository's existing locked
Playwright dependency and frontend/playwright.config.ts:

    npm ci
    npx playwright install --only-shell chromium
    npm run build
    npm run test:e2e

Run these commands in frontend. Set PLAYWRIGHT_PRODUCTION=1 for the
shared production-build smoke workflow.

The Discovery browser smoke covers inactive-by-default behavior,
anonymous access, TR/EN switching and horizontal overflow at 375
and 1366 pixels. No deployable synthetic capability route is added.

Capability-enabled functionality, the actual authenticated main
page, response projection and request retirement are exercised
by the Vitest suites using synthetic HTTP responses.

The current browser smoke is not a replacement for full
capability-enabled browser acceptance or the previous axe audits.

## 10. Docker verification

The actual frontend worktree, without the synthetic fixture, was used
for both Docker builds.

| Verification | Observed result |
| --- | --- |
| Docker frontend test target | Built successfully |
| Docker ESLint and TypeScript | Passed |
| Docker Vitest | 121 passed, 11 files, 9.24 s |
| Combined Docker lint/type/test step | 24.9 s |
| Docker production build step | 17.5 s |
| Production image | Built successfully |
| Static page generation | 6/6 |
| Runtime health endpoint | status ok |
| Runtime identity | nextjs, UID 1001 |
| Runtime network | none |
| Most Fitting route | Reachable |

Docker dependency installation layers were cached; the test and
production build steps executed.

The production container and temporary browser server were removed
after verification.

## 11. Outstanding integration gates

The following are not completed by this contribution:

- O12 routing, authorized destination and cross-service identity.
- Production authentication and verified active-student enforcement.
- Authoritative feature-availability propagation and revocation.
- Approved processing policy and actual embedding recipients.
- Published opportunity and profile destination route integration.
- Production HTTPS, CORS/CSRF and session lifecycle verification.
- Real-data consent and account-erasure acceptance.
- End-to-end latency, Lighthouse and usability acceptance.

The default frontend remains inactive for Discovery until the
integration owner provides the approved capability.

PR #121 contains separately reviewed frontend dependency remediation.
The existing dependency lockfile is deliberately unchanged here.
The inherited eight npm audit findings were still reported by the
snapshot installation. Integrate the reviewed remediation normally
after it becomes available on the shared base branch.

No production activation, real-student-data processing or shared
dependency completion is claimed.

## 12. AI usage and effort

ChatGPT GPT-6.2 assisted with contract analysis, implementation,
test-first regressions, PowerShell automation, browser harness design,
verification-log interpretation and documentation.

The contributor executed the local tests, browser acceptance and
Docker builds.

The verification workflow also required correction of a PowerShell
native-argument quoting error and a mistyped artifact checksum. The
integrity guards prevented execution until the checksum matched.

Exact human effort duration and AI token consumption were not
recorded. Test and build durations above are measured execution
durations, not estimates of contributor effort.


## 13. December 18 review corrections

The frontend is synchronized with the corrected Discovery backend
and the shared authentication implementation.

Existing Discovery regressions now use AuthProvider and the
browser-session client with synthetic session and AI-search HTTP
responses. Main-search storage and authentication storage are
distinguished from Discovery state.

The shared request contract documents typed authorization errors,
including browser_session_changed. Additive response fields are
discarded, while required fields and canonical links retain strict
validation. Turkish resources use readable UTF-8.

Observed RED verification: all 55 migrated original tests passed.
Six new positive controls passed and three new correction
regressions failed as expected, giving 61 passed and 3 failed
across 64 cases in 8.12 seconds.

A PowerShell/npm argument-filter issue caused both groups to run
together. The three failures were inspected and matched the
intended RED findings.

The synchronized npm ci reported zero vulnerabilities, unlike
the historical December 11 dependency installation.

The production capability remains absent. O12 and production
activation gates remain open.

Final local verification on December 18, 2026:

| Verification | Observed result |
| --- | --- |
| GREEN review regressions | 9 passed, 3.54 s |
| Complete Discovery regression | 64 passed, 4.22 s |
| Main AI-search regression | 31 passed, 3.92 s |
| Complete frontend regression | 257 passed, 19 files, 13.21 s |
| Shared Chromium smoke tests | 3 passed, 5.6 s |
| ESLint | Passed |
| Fresh Next.js type generation | Passed |
| TypeScript before and after build | Passed |
| Production build | Passed |
| npm production dependency audit | Zero reported vulnerabilities |
| Linux Docker frontend test target | Passed |
| Docker production image build | Passed |
| Backend scope integrity | Unchanged |
| Git whitespace verification | Passed |

The integrated frontend suite and Chromium smoke suite contain
260 distinct passing automated cases. Focused reruns and Docker
tests are not counted again.

The Docker frontend test step completed in 29.1 seconds.
The Docker production build step completed in 16.7 seconds.

The shared Chromium workflow emitted the inherited Next.js
standalone-server configuration warning but passed all three tests.
Git also emitted non-blocking CRLF/LF normalization warnings.

The new browser cases exercise anonymous access and inactive
Discovery behavior in English and Turkish at 375 and 1366 pixels.
They do not constitute fresh capability-enabled browser acceptance,
axe audits, Lighthouse scoring or real-data authorization testing.

The backend remains unchanged relative to corrected PR #126.
Production capability installation, O12 routing, consent,
destination integration and activation remain outstanding.

ChatGPT GPT-6.2 assisted review analysis, source corrections,
authentication-test migration, regression design, verification
commands and documentation. The contributor executed the local
commands and inspected their results. Exact human effort minutes
and AI development-token counts were not recorded.
