# Student profile management and private CV lifecycle

WBS-3.1, with integration of WBS-4.2 and WBS-14.4.

Related issues: #113, #64 and #101.

## 1. Scope

The profile module provides:

- Verified-student structured profile management.
- Education, skills, languages, projects, interests and preferences.
- Server-calculated profile completeness.
- A transactional interface for the initial profile credit reward.
- Versioned explicit CV processing consent.
- Private PDF upload, replacement and deletion.
- Durable filesystem cleanup and recovery.
- Background CV summary processing and retry protection.
- A summary reader for AI search.
- A responsive Turkish and English profile interface.

CV autofill (WBS-3.2) is contingent and is not implemented here.
The CV Adaptor and discovery workflows are separate activities.

## 2. Architecture

### Backend

| Component | Responsibility |
| --- | --- |
| `profiles/models.py` | Validated structured profile models |
| `profiles/completeness.py` | Completeness and reward qualification |
| `profiles/updates.py` | Section-level profile PATCH semantics |
| `profiles/db_repository.py` | PostgreSQL profile persistence |
| `profiles/service.py` | Profile service and reward contract |
| `profiles/eligibility_adapter.py` | Eligibility profile conversion |
| `profiles/cv_consent.py` | Versioned consent policy and receipt |
| `profiles/cv_models.py` | Private CV document metadata |
| `profiles/cv_storage.py` | Private filesystem storage |
| `profiles/cv_pdf.py` | Bounded, isolated PDF extraction |
| `profiles/cv_upload.py` | Bounded streaming multipart parsing |
| `profiles/cv_repository.py` | CV persistence and cleanup contracts |
| `profiles/cv_db_repository.py` | Transactional CV persistence |
| `profiles/cv_service.py` | Upload, replacement and deletion |
| `profiles/cv_cleanup.py` | Recoverable private file cleanup |
| `profiles/cv_summary_repository.py` | Summary processing contracts |
| `profiles/cv_summary_db_repository.py` | Durable claims and summary persistence |
| `profiles/cv_summary_worker.py` | Summary processing orchestration |
| `profiles/cv_summary_reader.py` | Current summary and AI search adapter |
| `profiles/runtime*.py` | Runtime composition and resource protection |
| `cv_summary/` | Existing WBS-4.2 generation and grounding core |

The profile and CV services own their business logic.
The runtime owns database connections, dependency composition,
resource limits and background worker lifecycle.

### Frontend

The `/profile` route uses the shared WBS-14.4 UI components
and language provider.

Each structured profile section is saved independently.
Unsaved values in other sections are preserved.
The completeness indicator uses server-calculated values.

The CV panel presents the current document metadata, consent
disclosure, upload controls, deletion confirmation and summary.

The frontend does not persist profile data or CV summaries in
localStorage or sessionStorage.

## 3. API contracts

All endpoints require an active, verified Student account.
The account identity comes from authentication, not a user ID
supplied in a profile request body.

| Method | Path | Success |
| --- | --- | --- |
| GET | `/profiles/me` | 200 |
| PATCH | `/profiles/me` | 200 |
| GET | `/profiles/me/cv/consent` | 200 |
| GET | `/profiles/me/cv` | 200 |
| POST | `/profiles/me/cv` | 201 |
| DELETE | `/profiles/me/cv` | 204 |
| GET | `/profiles/me/cv/summary` | 200 |

The API uses the shared ADR-0004 error format.
Private endpoints reject missing authentication or insufficient
account permissions.

Runtime dependencies that are unavailable fail closed.

### 3.1 Structured profiles

Example profile response:

```json
{
  "education": [],
  "skills": ["Python", "PostgreSQL"],
  "languages": [{ "code": "en", "level": "B2" }],
  "projects": [],
  "interests": ["Software engineering"],
  "preferences": {
    "locations": [],
    "opportunity_types": []
  },
  "completeness": {
    "completed_sections": 2,
    "total_sections": 5,
    "percentage": 40,
    "qualifies_for_reward": false
  }
}
```

PATCH accepts any subset of the profile sections.

Example:

```json
{
  "skills": ["Python", "PostgreSQL"]
}
```

Unspecified sections remain unchanged.
An explicitly empty array clears the corresponding section.
A supplied preferences object replaces the preferences section.

Education entries contain:

- `institution`
- `degree_level`
- `field`
- `start_date`
- `end_date` (optional)
- `grade` (optional)
- `grade_scale` (optional)

Supported degree levels:

- `bachelor_student`
- `bachelor`
- `master_student`
- `master`
- `phd_student`
- `phd`

Project entries contain `title` and `description`.

Language entries contain an ISO 639-1 `code` (for example `en`) and a CEFR `level`
(`A1` to `C2`). Each language can be listed once. The eligibility check reads them for
language requirements (WBS-7.1); without them, a language requirement cannot be checked.

The backend validates dates, grades, required fields and
structured section types.

Completeness uses five sections (FR-18); languages are eligibility data and do not count.
At least four must be complete,
including education and skills, for reward qualification.

Reward qualification is not evidence of actual credit issuance.
Production issuance requires the WBS-11.1 transactional ledger
adapter and a stable, idempotent reward key.

### 3.2 Consent disclosure

GET `/profiles/me/cv/consent` returns:

- `consent_version`: the current versioned policy identifier.
- `external_services`: names of configured external recipients.

The server derives the version from the policy revision and
the normalized external recipient list.

The student must explicitly accept the current disclosure.

An empty recipient list represents an explicitly configured
local-only policy, not an unspecified policy.

The production deployment must disclose every actual external
recipient. Provider changes require coordinated consent-policy
updates.

### 3.3 PDF upload and replacement

POST `/profiles/me/cv` accepts multipart/form-data:

| Field | Value |
| --- | --- |
| `file` | PDF binary |
| `accepted` | Literal `true` or `false` |
| `consent_version` | Current 64-character lowercase hexadecimal version |

Only explicit acceptance of the current policy allows processing.

The maximum file size is 10,000,000 bytes (10 MB).
The PDF must contain extractable text.
Encrypted PDFs are rejected.

Extraction also applies:

- Maximum 20 pages.
- Maximum 100,000 extracted characters.
- A bounded subprocess timeout.
- Additional CPU and memory limits on Linux.

The request parser limits multipart fields, headers and total
request size independently of the declared Content-Length.

The original filename is not used as the storage path.

Successful upload returns public document metadata:

- `id`
- `size_bytes`
- `consent_version`
- `consented_at`
- `uploaded_at`

Storage keys and filesystem paths are never returned by this
metadata endpoint.

A successful replacement creates a new document identity and
invalidates the previous document and summary.

A rejected replacement does not intentionally retire the existing
document. A network failure can leave the client uncertain whether
the operation committed; refresh the current metadata before retrying.

### 3.4 CV deletion

DELETE `/profiles/me/cv` returns 204.

Deletion is idempotent when no current document exists.
Metadata and dependent summaries are removed transactionally.

The physical file is retired through the durable cleanup journal.
A 204 response does not itself prove physical file deletion.

The interface informs the student that cleanup is scheduled.

A separate password-confirmed account-erasure workflow belongs
to the authentication module (FR-09).

### 3.5 CV summary

GET `/profiles/me/cv/summary` returns either:

```json
{
  "status": "pending",
  "summary": null
}
```

or:

```json
{
  "status": "ready",
  "summary": {
    "skills": ["Python"],
    "interests": ["Machine learning"]
  }
}
```

An empty ready summary is a valid successful result.

A pending summary may represent queued work, disabled processing,
an obsolete policy or a failed attempt with retries remaining. The API also
returns `{"status":"unsupported","summary":null}` when the current immutable CV
has no safely attributable, supported evidence, and
`{"status":"exhausted","summary":null}` when the retry budget is spent and
no live final claim remains. Neither terminal state is a ready summary or
a source for AI search. The bilingual client explains the result and allows
the student to replace the CV; a replacement creates a fresh pending job.

Unsupported evidence is not dispatched or retried. Persistence retains the
existing pending/ready SQL constraint and represents the absence of a next
scheduled attempt with PostgreSQL's positive-infinity timestamp. The read
query maps that schedule to unsupported; it also recognizes historical
exhausted jobs. No migration or unrelated consent/recipient change is needed.
The selector still denies ambiguous ownership or negated qualifications
across the document. Only exact, neutral non-qualification metadata lines
(e.g. "References: not available") are excluded from the unsafe-context scan;
they never enter the model payload.

The summary reader exposes ready, consent-compatible summaries to
the existing AI search port. It does not expose the original PDF.

#### The paragraph and the inferred interests

A ready summary can have two more fields: `highlights`, a paragraph of at most
600 characters or `null`, and `inferred_interests`, at most 4 names of interest
entries of the catalogue (the table allows 8). The page shows them under the label "AI-generated".

Only a model on the same machine gets them (`app/ai/recipient.py`): an exact
local address, no API key, no proxy and no redirect. `CvSummaryReader.text`
gives the two lists alone, and candidate ranking uses it. `local_text` gives
the whole summary. Most Fitting decides for each of its two calls, the
embedding query and the ranking prompt: a hosted or unknown recipient gets the
two lists. A summary with a paragraph and no list needs two local recipients;
otherwise the answer is "no CV summary".

The reader checks a stored paragraph again and leaves out one that does not
pass the checks of today.

**Consent.** The disclosure has a new text, so the demo files have a new
revision, `local-demo-v2`. Each deployment must set a new
`SYNAPSEITU_CV_CONSENT_REVISION` with this version. A CV with the old consent is
not processed, and its old summary is not shown and not used for Most Fitting:
the student uploads the CV again.

The worker makes a second call to the local model. The call does not need the
lists: the person's own CV with no supported list gets the paragraph too, and
its lists are empty. A denied document gets no call and stays `unsupported`:
a document that is not the person's own CV, that has an instruction for the
model, or that has a heading with a doubt. So "Unsupported evidence is not
dispatched" above holds for the list call and for a denied document; the text
of a CV that is not denied goes to the local model for the paragraph.

- **What the model reads** (`prepare_matching_text`): the CV text without
  contact data, home addresses, the name of the account, numbers of 7 or more digits, links,
  grades, lines of private data (birth place, nationality, marital status,
  military service), university names, persons with a title and the
  references. At most 8,000 characters. The code names the language of the
  paragraph (Turkish or English) in the prompt.
- **Admission**: the same as for the first call. The recipient check, the
  feature switch, the consent policy and a dispatch receipt come before each
  attempt. One immediate retry, with no feedback.
- **What is kept** (`with_matching`): each sentence of the paragraph is
  checked by itself. It stays only with no personal data and no instruction, with numbers and judgement words that the CV has,
  and with at most 30 % of its words not in the CV (another form of a word of
  the CV is a word of the CV). An interest only when it
  is an entry, its quote is in the CV word for word, and no line of the quote
  has a word of doubt.
- **Failure**: a failed call leaves the summary pending and is tried again.
  The last attempt stores the lists alone. With no list there is nothing to
  store: the attempts end as `exhausted`. With no list and an answer of which
  nothing passes the checks, the summary is `unsupported`.
- **A generator that breaks the contract**: an answer that came with no
  admitted attempt is not kept.

Limits: the checks compare words and do not prove that a sentence is true. A
given name alone, the name of another person, the name of a company and the
abbreviation of a university ("ITU") are not all found. A surname that is
also a common word is removed from the text for the model.

### 3.6 Error handling

Representative HTTP error statuses:

| Status | Meaning |
| --- | --- |
| 401 | Authentication required |
| 403 | Account is not permitted to access the feature |
| 404 | No current CV exists |
| 409 | Upload reservation expired or unavailable |
| 413 | PDF or multipart request exceeds the applicable limit |
| 422 | Invalid profile data, PDF or processing consent |
| 503 | Runtime unavailable, processing failure or capacity exhausted |

The frontend translates stable error codes rather than presenting
raw exception messages.

Generated OpenAPI documentation is the authoritative endpoint
schema for the running backend.

## 4. Persistence and recovery

The existing `student_profiles` table stores structured sections.

The CV schema introduces:

| Table | Purpose |
| --- | --- |
| `cv_documents` | Current private CV metadata |
| `cv_summaries` | Current summary and durable processing state |
| `cv_file_intents` | Owner-correlated staged upload and retired file cleanup journal |
| `cv_summary_dispatch_intents` | Unresolved application-level AI dispatch receipts |

Schema scripts:

- `backend/migrations/cv_profiles.up.sql`
- `backend/migrations/cv_profiles.down.sql`
- `backend/migrations/cv_summary_jobs.up.sql`
- `backend/migrations/cv_summary_jobs.down.sql`
- `backend/migrations/cv_summary_highlights.up.sql`
- `backend/migrations/cv_summary_highlights.down.sql`

These scripts are tested against disposable PostgreSQL databases.

Alembic revision registration must follow the coordinated migration
chain. Do not independently apply the scripts to the shared staging
or production database.

### Upload consistency

A staged upload intent is committed before private storage is
written.

Activation replaces the current document and creates a pending
summary in a database transaction.

The previous document is retired through the cleanup journal.

Account authorization, reservation ownership and reservation validity are
checked again before activation. Minimal owner correlation survives account
deletion in recovery records without a cascading foreign key. These UUIDs
remain personal data and are not public API fields.

### Cleanup consistency

Cleanup workers claim eligible journal entries using database
locking.

Physical deletion is idempotent only within verified private storage.
Missing or changed storage identity is a cleanup failure, not proof that a
file is absent. A successful metadata deletion response (204) does not
certify completed physical cleanup.

A successful deletion removes the journal entry transactionally.
Failures are recorded for later retry, up to the automatic retry
limit.

Exhausted entries remain available for operator investigation.

### Summary consistency

Summary workers use durable claims with unique tokens and expiry
times.

The initial background attempt plus three retries gives a maximum
of four claimed attempts.

A crashed worker's claim can expire and be replaced if attempts
remain.

Database transactions do not remain open during AI generation.

A completed AI result is accepted only for the corresponding
current document and valid claim.

Deleted or replaced summaries cannot be recreated through a
stale worker completion.

The WBS-4.2 core allows one immediate retry. CV summary processing does not
send prior raw model responses or schema feedback on retries. The worker
selects bounded, explicitly labelled, allowlisted skills and interests;
unsupported or ambiguous evidence is omitted. Persisted results are restricted
to the selected evidence and its original category. This provisional selector
is deliberately conservative and is not general semantic CV understanding or
comprehensive DLP. Disabled or misconfigured processing before admission
releases an unused durable claim when it is still current.

Every request obtains fresh authorization under student-first and summary-row
locks. A unique dispatch receipt is committed before backend invocation. No
ordinary database transaction spans the network request. A known returned
backend reply settles only that dispatch; exceptions, timeouts and interrupted
requests retain their own receipts. A successful retry cannot settle an earlier
uncertain request. Deletion and lease expiry never cascade-delete receipts.
The summary-jobs downgrade refuses to discard outstanding receipts.

### Account-erasure handoff (WBS-1.1 / #76)

The authentication owner must confirm the password, revoke credentials and
serialize account invalidation against the same authoritative student lock.
A committed hard deletion prevents new reservations and dispatch admission
for that account; already admitted processing remains potentially in flight.
The application-generated account identity must not be reused.

The internal `read_cv_erasure_obligations(session, owner_id)` query in
`profiles/cv_erasure.py` reports, in one statement snapshot, whether the account
exists, current CV metadata count, outstanding and exhausted file intents,
and unresolved dispatch receipts. The caller uses a fresh transaction after
account deletion commits. Missing schema or query errors fail closed. The
query is not a public API and does not implement password confirmation,
credential revocation, or durable cross-module erasure receipts.

`tracked_obligations_clear` means that the account is absent and these
particular tracked records are clear. It does not certify provider-side
retention, backups, caches, process memory or other modules' personal data.
Do not mark an account-erasure request complete based solely on this query.
Exhausted cleanup and uncertain dispatch receipts require an authorized
operator reconciliation path, not TTL deletion or forced settlement. That
workflow and provider retention evidence remain deployment blockers.

## 5. Runtime configuration

The profile runtime is disabled by default.

| Environment variable | Purpose |
| --- | --- |
| `SYNAPSEITU_PROFILES_ENABLED` | `1` enables runtime initialization |
| `SYNAPSEITU_PROFILES_DATABASE_URL` | Async PostgreSQL connection URL |
| `SYNAPSEITU_PRIVATE_CV_ROOT` | Absolute private storage path |
| `SYNAPSEITU_PRIVATE_CV_STORAGE_ID` | Nonzero UUID of the independently provisioned private storage namespace |
| `SYNAPSEITU_CV_CONSENT_REVISION` | Current policy revision |
| `SYNAPSEITU_CV_EXTERNAL_SERVICES` | JSON array of actual external recipients |

The database URL must use the `postgresql+asyncpg` driver.

Missing or invalid required configuration prevents runtime
initialization.

Startup also checks that required persistence exists.

The production runtime must be integrated with the shared
authentication, credit and administration modules.

Do not enable the profile runtime in the ordinary deployment
until its migrations, storage and required adapters are ready.

### Resource limits

Initial programmatic runtime defaults:

| Resource | Default |
| --- | --- |
| Concurrent upload requests per process | 2 |
| Concurrent PDF extractions per process | 2 |
| PostgreSQL pool size per process | 5 |
| Upload reservation window | 5 minutes |
| Cleanup retry delay | 1 minute |
| Summary processing lease | 5 minutes |
| Summary retry delay | 5 minutes |
| Worker polling interval | 2 seconds |

These are initial engineering defaults, not measured performance
targets.

The limits are process-local. Multiple application replicas require
coordinated storage and aggregate resource planning.

### Private storage deployment

The storage location must:

- Be outside public/static serving directories.
- Have owner-only access on Unix.
- Use appropriate Windows ACLs where applicable.
- Be writable by the runtime container user.
- Persist across application container replacement.
- Be accessible to every process responsible for its cleanup.

The backend production image runs as UID 1001.

A deployment must provision a suitable private persistent volume.
The image alone does not provision that volume. A deployment operator must
provision the directory and an owner-controlled regular `.cv-storage-id`
file containing the canonical configured UUID (ASCII, optionally one LF).
Keep the expected UUID in independent trusted deployment configuration.
Never automatically initialize a missing marker or generate a replacement
identity on restart. Existing data and recovery obligations must be reconciled
before any storage namespace migration. Missing, malformed or mismatched
markers reject startup; changed live identity prevents successful cleanup.
A copied marker and matching configuration are not proof of the original
volume's identity. Trusted provisioning, persistent mounts, ACLs and backup
policy remain mandatory; Windows path-based operations have residual races.

## 6. Security and privacy boundaries

Implemented safeguards:

- Verified-student authorization and authoritative account checks.
- User-scoped profile and CV queries.
- Strict structured profile validation.
- Section-level updates.
- Explicit versioned CV processing consent.
- Bounded multipart parsing and PDF extraction.
- Random private storage keys.
- No publicly exposed original-file retrieval endpoint.
- Durable file retirement and cleanup recovery.
- Conditional summary persistence.
- Stale worker result rejection.
- Sanitized error handling and operational worker messages.
- Shared process-local concurrency protection.
- No browser storage of private profile or CV summary data.
- Observed-session checks before frontend mutations.
- Consent refresh required after a stale-policy rejection.

The WBS-4.2 core applies structured-output validation and grounding checks.
The profile worker additionally enforces the necessary-evidence boundary,
category-aware output restriction and per-request dispatch authorization.
The local-only summary backend requires an owned HTTP client, the exact
`http://127.0.0.1:11434/v1` base URL, no credential, no environment proxy,
no redirects and no client event hooks. Nonempty external-service policies
are not authorized by this adapter. These checks do not attest to the
local model process's own forwarding or retention behavior. Container
networking and any alternative recipient require a reviewed deployment design.

These controls do not guarantee that every possible sensitive
detail will be removed from arbitrary CV text or model responses.

### Outstanding security integration

Before deployment:

- Verify the integrated authoritative authentication and reactive browser-session
  flow in the agreed deployment, including session retirement.
- Confirm deployed HTTPS, credential transport, CORS and CSRF protection.
- Confirm all actual external recipients and tracing configuration.
- Review SQL and AI client logging configuration.
- Establish operational recovery for exhausted cleanup jobs.
- Configure transport-level request timeouts and rate limits.
- Coordinate persistent volume provisioning and backup retention.
- Verify complete password-confirmed account erasure.
- Verify authorization and privacy in the assembled production system.

An AI request admitted before account deletion may still reach the backend
after metadata deletion commits. Durable receipts track unresolved
application-level dispatches, not provider-side erasure. Strict ordering of
administration switches requires shared integration. The worker's generator
and callback composition assumes trusted in-process collaborators.

The current summary API does not return a document identity.
Concurrent cross-tab CV modifications may leave displayed metadata
and summaries temporarily inconsistent until refreshed.

The frontend's observed-session checks are not a replacement for
reactive authentication or backend authorization.

## 7. Requirements traceability

| Requirement | Implementation and verification status |
| --- | --- |
| FR-17 / US-12 | Structured profile model, validation, PATCH, editor and automated tests |
| FR-18 / US-14 | Completeness and reward transaction interface tested; real ledger integration outstanding |
| FR-19 / US-13 | Consent, PDF validation, private storage, replacement and deletion tested; final provider policy approval outstanding |
| FR-21 / US-15 | Existing summary core, durable claims, retry and stale-result tests; live runtime wiring outstanding |
| FR-09 / US-06 | Cascading metadata deletion and file recovery tested; full account-erasure workflow outstanding |
| NFR-06 | Private storage and versioned consent implemented; deployment policy verification required |
| NFR-07 | Bounded necessary-evidence selection, private retry payloads, category grounding and recipient checks tested; provider trace and retention review required |
| NFR-13 / MC-08 | Chromium checks passed at 375px and 1366px in both languages using synthetic authentication and API responses |
| NFR-14 / MC-09 | Accessible components and test selectors; Lighthouse and manual staging checks required |
| NFR-16 / MC-11 | Turkish and English resources and language-switch tests |
| NFR-18 / MC-13 | Durable retry limits and recovery tests |
| NFR-22 | Existing strict CV summary schemas |
| NFR-23 | Existing CV summary grounding checks and evaluation harness |

The Requirements Specification on main names Anthropic, Voyage AI
and Langfuse in FR-19 and NFR-06.

The consent model can describe configurable recipients, but the current
profile summary worker authorizes only the restricted local-only adapter
and an empty external-service list. Do not enable real CV processing until
the actual provider, retention, requirements revision and deployment are approved.

The team must reconcile this provider-policy difference through
the approved requirements revision process before claiming full
compliance with FR-19 and NFR-06.

## 8. Verification

### Backend

From the repository root:

```sh
docker compose up -d --wait db
```

From `backend/`:

```sh
uv run --locked ruff check . ../tests/backend
uv run --locked ruff format --check . ../tests/backend
uv run --locked python -m pytest
```

Set `SYNAPSEITU_TEST_POSTGRES=1` to enable the disposable PostgreSQL
integration tests when Compose PostgreSQL is available.

Windows PowerShell:

```powershell
$env:SYNAPSEITU_TEST_POSTGRES = "1"
uv run --locked python -m pytest
```

Focused profile and CV integration tests are located in
`tests/backend/integration/`.

These tests exercise real PostgreSQL and private filesystem storage.
Synthetic adapters replace unavailable teammate services and
external AI generation where appropriate.

### Frontend

From `frontend/`:

```sh
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm audit
npm audit --omit=dev
```

Profile tests:

- `tests/frontend/profile-api.test.ts`
- `tests/frontend/profile-page.test.tsx`

### Browser verification

`tests/frontend/profile-browser-check.cjs` verifies the rendered
profile interface using Playwright Chromium.

The browser script expects:

- A disposable frontend at `http://127.0.0.1:3002`.
- A synthetic Student identity in that disposable frontend.
- API base URL `http://127.0.0.1:39999` at frontend build time.
- Playwright installed outside the project dependency tree.

It intercepts the isolated API requests and supplies synthetic
responses.

Never replace production authentication with the synthetic browser
identity.

### Docker

From the repository root:

```sh
docker build -f backend/Dockerfile --target test -t synapseitu-backend:test .
docker build -f frontend/Dockerfile --target test -t synapseitu-frontend:test .
docker build -f backend/Dockerfile -t synapseitu-backend:profile-check .
docker build -f frontend/Dockerfile -t synapseitu-frontend:profile-check .
```

These commands verify the Linux test and production image builds.

The isolated test-stage build is not a substitute for the local
PostgreSQL integration test run.

## 9. Recorded verification baseline

Local verification reported on 2026-12-09:

| Check | Result |
| --- | --- |
| Full backend regression | 953 passed, 6 skipped |
| PostgreSQL integration tests | 103 passed |
| Runtime focused regression after lint correction | 42 passed |
| Frontend regression | 101 passed |
| New profile frontend tests | 35 passed |
| Ruff lint and format | Passed |
| ESLint and TypeScript | Passed |
| Next.js production build | Passed |
| npm full dependency audit after remediation | 0 reported vulnerabilities |
| npm production dependency audit | 0 reported vulnerabilities |
| Backend Linux test image | Built successfully |
| Frontend Linux test image | Built successfully |
| Backend production image | Built successfully |
| Frontend production image | Built successfully |
| Production backend import | Passed |
| Backend and frontend runtime identity | UID 1001 |

The Docker and npm evidence corresponds to commit `618bf41`.

### Subsequent privacy and browser verification - 2026-12-09

| Check | Result |
| --- | --- |
| Additional privacy regression tests | 5/5 passed |
| Total profile frontend tests | 40/40 passed |
| Full frontend regression | 106/106 passed |
| ESLint | Passed |
| TypeScript | Passed |
| Next.js production build | Passed |
| npm dependency audit | 0 reported vulnerabilities |
| Playwright Chromium checkpoints | 20/20 passed |
| Mobile profile workflow (375px) | Passed |
| Desktop profile workflow (1366px) | Passed |
| Turkish and English responsive layouts | Passed |
| Keyboard skip-link behavior | Passed |
| Independent section saves | Passed |
| Unsaved input preservation | Passed |
| Explicit consent and CV replacement | Passed |
| Native dialog cancellation | Passed |
| Confirmed CV deletion | Passed |
| Unexpected browser JavaScript errors | None |
| Unexpected intercepted API requests | None |
| Disposable test environment cleanup | Passed |

The browser verification uses a disposable standalone Next.js
build with a synthetic student identity and intercepted HTTP
responses. The production authentication module is unchanged.

The browser checks establish responsive layout and client-side
workflow behavior under controlled conditions. They do not
establish real authentication, production API integration,
complete account erasure or Lighthouse accessibility compliance.

The combined local regression baseline is 953 passing backend
tests and 106 passing frontend tests, with six additional
skipped backend tests.

## 10. Integration and delivery status — 2026-12-20

The profile/private CV feature is integrated in dev through the merged
[#181](https://github.com/yalcinfu22/SynapseITU/pull/181) and
[#182](https://github.com/yalcinfu22/SynapseITU/pull/182). The original
[#114](https://github.com/yalcinfu22/SynapseITU/pull/114) was closed as
superseded, not merged separately. Its implementation, review and earlier
test evidence remain traceable. The authenticated profile page, opt-in
private CV runtime, transactional profile credit reward and eligibility
read adapter are present. See [the integrated runtime guide](student-profile-integration.md)
for configuration and the current migration chain.

### Acceptance and evidence

| Scope | Evidence and status |
| --- | --- |
| Structured profile, completeness, reward and eligibility | Real profile/credit integration and persisted application eligibility: [test_application_storage.py](../tests/backend/integration/test_application_storage.py), [test_profile_storage.py](../tests/backend/integration/test_profile_storage.py), [test_profile_completeness.py](../tests/backend/unit/test_profile_completeness.py). |
| Transactional reward | Repeated qualifying saves award 10 credits once in the assembled acceptance. [test_postgres_allowance.py](../tests/backend/integration/test_postgres_allowance.py) covers rollback and idempotence; the full concurrent qualifying-save and below-threshold/recompletion acceptance combination remains to be explicitly verified. |
| Consent and private PDF lifecycle | [test_cv_service.py](../tests/backend/unit/test_cv_service.py), [test_cv_upload_api.py](../tests/backend/unit/test_cv_upload_api.py), [test_private_cv_storage.py](../tests/backend/unit/test_private_cv_storage.py), [test_cv_db_repository.py](../tests/backend/integration/test_cv_db_repository.py), [test_cv_persistence.py](../tests/backend/integration/test_cv_persistence.py). |
| Recoverable cleanup and retired summary fencing | [test_cv_cleanup.py](../tests/backend/unit/test_cv_cleanup.py), [test_cv_summary_integration.py](../tests/backend/integration/test_cv_summary_integration.py), [test_profile_runtime_integration.py](../tests/backend/integration/test_profile_runtime_integration.py). Explicit CV deletion is implemented; coordinated full-account deletion is separate. |
| Bilingual frontend | [profile-page.test.tsx](../tests/frontend/profile-page.test.tsx) and [profile-api.test.ts](../tests/frontend/profile-api.test.ts) cover editing, validation, consent, identity boundaries and language switching. Repeat the authenticated responsive/keyboard/skip-link walkthrough on the final redesigned release candidate. |
| Migration and review | [test_migration_chain.py](../tests/backend/unit/test_migration_chain.py) checks one head; [#182 teammate approval](https://github.com/yalcinfu22/SynapseITU/pull/182#pullrequestreview-6418059745). Account-erasure migration and outbox coordination are still separate. |

Contributor-executed verification recorded in
[#113](https://github.com/yalcinfu22/SynapseITU/issues/113#issuecomment-7866269134):
872 focused profile backend tests passed with seven Windows-specific skips
at `45c2445`; 25 assembled authenticated browser/PostgreSQL checkpoints
passed at `b1a80574e4aec8923a3dfd4a2087105d46fd825c` using six synthetic
accounts and generated PDFs. All five sections persisted, completeness
reached 100%, repeated saves produced exactly one 10-credit reward event,
invalid replacements preserved the original PDF, replacement/deletion and
physical cleanup passed, and role/account isolation and TR/EN responsive
behavior were verified. No real student data, mocked API or provider calls
were used in that assembled acceptance.

Previously inspected dev revision `8efaed1b55f7bfccdf218485c242941a6c0c65e9`. Its
[security scans](https://github.com/yalcinfu22/SynapseITU/actions/runs/50501411293)
passed. The subsequently synchronized Discovery frontend PR #136,
head `289e5905b253667e4a2402b26bae36390849c417`, includes this dev tree
and has green [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/50529829169)
(2,715 backend passes, 354 skips, two warnings; 493 frontend passes including
27 profile-page and 13 profile-API tests; Chromium smoke and production
image builds passed) and [security scans](https://github.com/yalcinfu22/SynapseITU/actions/runs/50529829186).
The standard backend Docker suite skips opt-in PostgreSQL cases. That run
is not fresh real-PostgreSQL or authenticated Profile browser acceptance on
the final release revision; the earlier assembled verification predates the
new shared UI redesign.

Source-status checkpoint on 2026-12-20 at dev
`f9963ddd498f94268c12cfe6dbca5725d8640124`: #136 is merged and the
selected CV Summary runtime #205 is merged; the overlapping draft #190
was closed without merging. The current migration head is
`password_reset_jobs`. #225 (unsupported/exhausted summary feedback) and
#189 (CV Adaptor) remain under review. These are source/PR status facts,
not new deployed or synthetic-data acceptance results.

### WBS-15.3 scoped security evidence

| Review item | Evidence and remaining gate |
| --- | --- |
| Shared guards and ownership | [test_profile_api.py](../tests/backend/unit/test_profile_api.py), [test_cv_api.py](../tests/backend/unit/test_cv_api.py) and [test_cv_upload_api.py](../tests/backend/unit/test_cv_upload_api.py) exercise verified-student, arbitrary-identity, unavailable service and denial paths. Profile GET/PATCH are no-store. No new credential flow introduced in this documentation update. |
| Input, database and file handling | Structured validation, bound SQL, 10 MB PDF limit, opaque storage UUIDs, restrictive storage identity, no public PDF endpoint; tests linked above. Validate actual HTTPS, CORS, logs, storage permissions and backup/retention in the deployed environment. |
| Consent and AI recipients | Versioned consent, minimized evidence, output validation, local-only recipient enforcement and durable dispatch receipts are implemented at the worker boundary with synthetic tests. The selected CV Summary runtime #205 is merged; #190 is closed as superseded. Processing is disabled by default. Approve the consent revision/recipient and verify deployed tracing/retention before activation. |
| Erasure and retention | Explicit CV deletion and cleanup are verified. Internal `read_cv_erasure_obligations` tracks file and dispatch obligations, not provider-side deletion or backups. #76/#179 must combine these with password confirmation, shared outbox, credit retention and authorized reconciliation before activation. |
| Reviews, migrations and CI | #182 approval, one-head regression and linked CI/security results above. General dependency and passive public-surface scans do not establish protected-route acceptance or zero findings on the final release candidate. |
| Admin audit actions | No admin write is introduced by the profile module documentation correction. Admin feature-switch/audit behavior belongs to WBS-2.2; the summary worker switch wiring was integrated in #205; final #64 acceptance remains open. |

### Remaining before closing #113

- Finish the explicit concurrent/recompletion reward acceptance and final
  integrated synthetic-data Profile regression, including responsive
  accessibility, keyboard and skip-link checks.
- Coordinate #76/#179 for password-confirmed account erasure with outstanding
  CV file cleanup, dispatch receipts, derived data, credit retention and the
  shared outbox. Do not claim complete erasure merely from a 204 CV delete or
  a successful cascade test.
- Verify the selected CV Summary runtime (#64/#205), including #225 and
  approved local recipient/consent, and the consented CV Adaptor workflow
  (#120/#189). Confirm the real admin switch and independent
  synthetic-data evaluation/acceptance before enabling either feature.
- Complete release-candidate security/privacy and deployment acceptance;
  preserve private storage provisioning, retention and operational recovery.

The Profile runtime remains an explicit opt-in on ordinary Compose;
summary processing is separately disabled by default. Do not use real
student CV data to establish acceptance. Keep #113 open until the applicable
gates are agreed and verified.

This status update is an AI-assisted review of merged source, GitHub
checks and the contributor's prior verification records. It does not claim
a new local test execution or production sign-off. The earlier evidence
sections are historical and apply only to their stated revisions.

## 11. Review correction evidence — 2026-12-11

Before the internal erasure-obligation query was added, the local Windows
verification reported 1,150 standard backend passes and 193 skips (186 opt-in
PostgreSQL cases and seven platform-specific cases), 89 CV summary integration
passes, 17 profile runtime integration passes, and 691 focused profile/CV unit
passes with seven skips. Ruff lint and formatting passed. The earlier cleanup
regression reported 149 PostgreSQL passes. These runs use synthetic CVs and
mock AI transports; they do not establish live-model behavior or production
integration. Two earlier initial-claim failures (idle worker / absent claim)
did not recur in focused and complete reruns. The root cause remains unknown;
read-only diagnostics were added and no assertion was relaxed.

The review corrections are separate local commits. Shared Alembic registration
and upgrade/downgrade on the complete migration chain, actual auth and session
integration (#76), admin settings (#83), shared gateway privacy (#119),
transactional rewards (#88/#115/#127/#128), provider retention and operational
reconciliation remain outstanding. Keep the runtime disabled by default until
these gates and renewed review are satisfied. Do not apply the draft CV SQL to
an existing database with private data as an upgrade procedure.

### Final review-correction verification (2026-12-11)

| Verification | Observed result |
| --- | --- |
| Complete PostgreSQL-enabled backend suite (Windows) | 1,338 passed, 7 skipped; 569.31 s |
| New erasure-obligation integration tests | 2 passed |
| Linux Docker standard backend suite | 1,157 passed, 188 skipped; 25.21 s |
| Backend Ruff lint and formatting | Passed; 165 files formatted |
| Frontend unit/component tests (Windows) | 106 passed across 11 test files; 14.40 s |
| Frontend unit/component tests (Docker) | 106 passed across 11 test files; 17.17 s |
| Frontend lint and TypeScript checks | Passed locally and in Docker |
| Frontend production build | Passed |
| Frontend npm installation audit | 0 reported vulnerabilities |
| Backend and frontend Docker test stages | Both passed |
| Backend and frontend runtime images | Both built successfully |
| Git diff whitespace check | Passed |

All seven Windows-specific skips passed in the Linux Docker
standard suite. The 188 PostgreSQL integration cases were
executed in the PostgreSQL-enabled Windows run, not inside
the Docker test stage.

Across these complementary environments, all 1,345 collected
backend cases passed. The 106 frontend cases also passed in
both environments. Repeated executions are not additional
distinct regression cases.

These checks establish component and disposable-database
verification, not production deployment approval. Production
images were built but the assembled production profile runtime
was not activated.

The earlier intermittent initial-claim failures remain unresolved.
No sleeps, automatic failure retries or relaxed assertions were
introduced to conceal them.

Account deletion prevents new eligible reservations and dispatch
admissions. Existing staged reservations may remain pending until
their cleanup deadline. Immediate reservation retirement and the
full cross-module erasure completion contract require coordination
with WBS-1.1. Uncertain dispatch receipts must not be cleared
solely because a lease expires.

Real CV processing remains disabled pending shared integration,
migration registration, provider retention verification, operational
reconciliation and renewed reviewer acceptance.

## Bilingual evidence-attribution correction (2026-12-11)

Follow-up to the targeted re-review of commit `5fff4f5`:

https://github.com/yalcinfu22/SynapseITU/pull/114#pullrequestreview-6296115141

The restricted CV summary evidence selector now rejects additional
Turkish ownership-denial inflections, ASCII Turkish variants and
explicit third-party ownership statements. Unknown explicit section
headings with an empty inline value also deny evidence selection.

The selector retains its conservative document-wide rejection policy.
Canonical vocabulary, category restrictions and existing private
metadata minimization are unchanged. Valid bilingual qualification
lists and technical terminology remain covered by positive controls.

This correction complements the retrospective ownership correction
in CV Adaptor PR #124 at `d0e15f7`. The two modules deliberately retain
different context policies: the summary selector rejects the entire
selection when recognizable unsafe context is present, whereas the
adaptor can preserve unrelated affirmative evidence under its
supported source-context contract.

Eight selector regressions and eight corresponding PostgreSQL worker
regressions were added. Six new selector cases reproduced the defect
before implementation; two additional cases preserved existing
denial behavior. Exact Turkish Unicode inputs were verified.

The worker tests at that historical checkpoint established that rejected
evidence did not reach the synthetic generator. The UC-03 follow-up now
reports unsupported evidence immediately without retrying it; transient
provider/extraction errors retain the bounded retry schedule.

### Verification

| Check | Observed result |
| --- | --- |
| Selector RED | 6 failed, 53 passed |
| Complete selector GREEN | 59 passed; 0.18 s |
| Focused profile/CV unit suite | 699 passed, 7 skipped; 15.09 s |
| Standard backend regression | 1,158 passed, 203 skipped; 20.03 s |
| Targeted PostgreSQL worker tests | 17 passed; 47.14 s |
| Complete CV Summary PostgreSQL suite | 99 passed; 275.12 s |
| Profile runtime PostgreSQL suite | 17 passed; 50.11 s |
| Ruff lint and formatting | Passed; 165 files |
| Git whitespace check | Passed |

The standard backend skips comprise 196 opt-in PostgreSQL cases
and seven Windows-specific cases. The focused PostgreSQL runs
use disposable databases and synthetic CVs.

All 16 additional attribution regressions passed, bringing the
cumulative review-correction count to 204 cases.

The previous intermittent initial-claim failures did not recur in
these integration runs. Their root cause remains unresolved.

The context rule remains heuristic, not comprehensive semantic
attribution or DLP. Unknown explicit empty-value headings may cause
legitimate documents to be excluded. Arbitrary prose and unrecognized
ownership-denial formulations remain limitations.

No complete PostgreSQL-enabled backend rerun, new application Docker
build or live-model evaluation was performed for this scoped change.
Earlier complete verification results apply to their tested revisions.

The runtime remains disabled and the existing production activation
gates remain unchanged. The account-erasure admission contract
acknowledged in the renewed review still requires shared integration
and operational reconciliation under #76.

AI usage (WBS-16.5): ChatGPT GPT-6.2 assisted with regression design,
the scoped bilingual attribution correction and documentation.
The contributor executed and inspected local verification, including
the disposable PostgreSQL tests. Exact token usage was not recorded.

### Independent local CV-summary activation (WBS-4.2)

The existing profile CV-summary panel and Most Fitting runtime consume the
current ready summary. This opt-in composition starts the existing summary
worker without depending on the separate CV Adaptor integration. It does not
change the private CV upload API, the database schema, the AI allowance, or
the ranking provider configuration.

For an approved synthetic-data demo, use the existing profile-runtime
provisioning steps above, migrate the database to head, and start the backend
and trusted local model in the same network namespace. In the backend process:

```sh
export SYNAPSEITU_CV_SUMMARY_ENABLED=1
export LLM_BASE_URL=http://127.0.0.1:11434/v1
export SYNAPSEITU_CV_EXTERNAL_SERVICES='[]'
```

Use a new, agreed consent revision for the local-only policy and obtain the
student's explicit consent before uploading or processing a CV. Do not
reuse consent associated with different recipients. The model URL must be
exactly the trusted loopback endpoint; the ordinary Compose host alias or
external AI endpoints are deliberately rejected. This setting remains off
by default. Enable the persisted `ai_feature.cv_summary` switch through the
approved administration/provisioning process. Without the switch the worker
does not dispatch. The configured private storage and general application
database must refer to the same deployed database.

After uploading a synthetic PDF, open the profile CV panel and refresh its
summary until ready. Most Fitting then reads the same current, validated
summary if AI search is enabled and eligible opportunities are present. The
AI search feature retains its own allowance and provider policies; enabling
CV summary does not automatically authorize another AI recipient. Test with
synthetic data only until deployment/consent decisions and browser acceptance
are confirmed. Account erasure, CV Adaptor and candidate ranking remain
separate integration work.

[#205](https://github.com/yalcinfu22/SynapseITU/pull/205) integrates the
selected runtime on dev. The original stacked draft
[#190](https://github.com/yalcinfu22/SynapseITU/pull/190) is closed as
superseded; its implementation and earlier evidence remain traceable.
[#225](https://github.com/yalcinfu22/SynapseITU/pull/225) tracks the
unsupported/exhausted summary feedback follow-up; its acceptance is pending.
