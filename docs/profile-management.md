# Student profile management and private CV lifecycle

WBS-3.1, with integration of WBS-4.2 and WBS-14.4.

Related issues: #113, #64 and #101.

## 1. Scope

The profile module provides:

- Verified-student structured profile management.
- Education, skills, projects, interests and preferences.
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

PATCH accepts any subset of the five profile sections.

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

The backend validates dates, grades, required fields and
structured section types.

Completeness uses five sections. At least four must be complete,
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
an obsolete policy, a failed attempt or an exhausted retry budget.

The summary reader exposes ready, consent-compatible summaries to
the existing AI search port. It does not expose the original PDF.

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
| `cv_file_intents` | Staged upload and retired file cleanup journal |

Schema scripts:

- `backend/migrations/cv_profiles.up.sql`
- `backend/migrations/cv_profiles.down.sql`
- `backend/migrations/cv_summary_jobs.up.sql`
- `backend/migrations/cv_summary_jobs.down.sql`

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

Account authorization and reservation validity are checked again
before activation.

### Cleanup consistency

Cleanup workers claim eligible journal entries using database
locking.

Physical deletion is idempotent.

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

The WBS-4.2 generation core retains its own immediate schema
retry behavior.

## 5. Runtime configuration

The profile runtime is disabled by default.

| Environment variable | Purpose |
| --- | --- |
| `SYNAPSEITU_PROFILES_ENABLED` | `1` enables runtime initialization |
| `SYNAPSEITU_PROFILES_DATABASE_URL` | Async PostgreSQL connection URL |
| `SYNAPSEITU_PRIVATE_CV_ROOT` | Absolute private storage path |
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
The image alone does not provision that volume.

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

The WBS-4.2 core applies structured-output validation, grounding
checks and best-effort personal-data minimization.

These controls do not guarantee that every possible sensitive
detail will be removed from arbitrary CV text or model responses.

### Outstanding security integration

Before deployment:

- Connect real authentication and reactive session handling.
- Confirm credential transport, CORS and CSRF protection.
- Confirm all actual external recipients and tracing configuration.
- Review SQL and AI client logging configuration.
- Establish operational recovery for exhausted cleanup jobs.
- Configure transport-level request timeouts and rate limits.
- Coordinate persistent volume provisioning and backup retention.
- Verify complete password-confirmed account erasure.
- Verify authorization and privacy in the assembled production system.

An external AI request already dispatched before account deletion
cannot necessarily be recalled.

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
| NFR-07 | Best-effort data minimization and sanitized errors; full provider trace review required |
| NFR-13 / MC-08 | Chromium checks passed at 375px and 1366px in both languages using synthetic authentication and API responses |
| NFR-14 / MC-09 | Accessible components and test selectors; Lighthouse and manual staging checks required |
| NFR-16 / MC-11 | Turkish and English resources and language-switch tests |
| NFR-18 / MC-13 | Durable retry limits and recovery tests |
| NFR-22 | Existing strict CV summary schemas |
| NFR-23 | Existing CV summary grounding checks and evaluation harness |

The Requirements Specification on main names Anthropic, Voyage AI
and Langfuse in FR-19 and NFR-06.

The implementation instead supports configurable actual recipients,
including an explicitly local-only policy.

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

## 10. Integration and delivery status

The primary profile and CV implementation has automated verification.

The feature is not yet production-ready.

Outstanding integration dependencies:

- WBS-1.1: authentication, session handling and account erasure.
- WBS-11.1: real transactional and idempotent reward adapter.
- WBS-2.2: administration feature-switch integration.
- WBS-4.2: reviewed summary dependency and live runtime construction.
- WBS-14.4: reviewed shared UI shell dependency.
- Coordinated Alembic registration and migration-chain testing.
- Live AI provider and consent-policy compatibility.
- Staging accessibility, performance and complete end-to-end tests.

PR #65 and PR #102 were imported locally as dependencies.
Their normal team review and merge processes remain separate.

Do not merge this feature into dev until the required dependencies,
migration sequence and production integration have been reviewed.
