# Endpoint authorization and privacy matrix (D4)

## Current evidence update - December 24, 2026

Reviewed development base: `3a7554d` (#286).
Local merge commit: `5a6bbb1`, with the authorization test
changes in the working tree.

This section supersedes outdated status and blocker statements
in the historical sections below. Historical results are retained
for traceability and are not current release evidence.

### Current validation

Environment: Windows, CPython 3.13.17, locked backend dependencies
installed with uv, PostgreSQL 17 with pgvector in an isolated
local test container.

| Validation | Result |
|---|---|
| Mounted authorization, AI retry privacy, security headers, applications and suggestions | 187 passed |
| Configured-runtime route inventory and authorization dependencies | 3 passed |
| PostgreSQL admin, notifications, sessions and password reset integration | 4 passed |
| Ruff check and formatting of the modified test file | Passed |

These are three focused test runs, not a full backend suite.
No skips or expected failures occurred in these runs.

### Current route authorization

The default inventory explicitly classifies public institution
detail, opportunity members and suggestions GET routes. Opportunity members (#272): everyone gets the count; only the owner and members get names through optional-user handling.
Institution member disclosure retains optional-user handling.
Institution mutations remain protected.

The configured application additionally exercises route composition
with authentication, mail delivery configuration, password reset,
administration, moderation and notifications enabled.

The structural tests verify expected routes, uniqueness,
OpenAPI consistency, authentication dependencies and administrator
guards. Credential establishment and recovery routes are classified
separately from access-token-protected endpoints.

Representative PostgreSQL tests verify administrator restrictions,
notification recipient isolation and preferences, session login,
refresh and logout, password reset revocation and replay protection.

Applications, boards, profiles, CV, ranking, chat, credits and
knowledge search are no longer classified as universally unmounted.
Route presence does not establish operational readiness or complete
behavioral coverage. The separately configured Discovery gateway
is outside this configured-runtime test fixture.

### Current findings and remaining limitations

| Finding | Current disposition |
|---|---|
| F1 - AI retry privacy (#119) | Resolved by #146; focused regression passed |
| F2 - Authentication wiring | Superseded by mounted authentication and passing session integration |
| F3a - Credit erasure | Tracked in #179; immutable identifying reward history requires an owner-approved retention policy |
| F3b - Account erasure | Remains inactive; complete physical erasure and activation are not established |
| F4 - CV worker | Historical path-sensitive test assertion remains in source; current CV isolation behavior not independently rerun |
| F5 - Usage metadata | Historical evidence retained; no new comprehensive usage audit |
| F6 - Ranking aliases | Historical source evidence retained; no new ranking-specific privacy run |

The historical #68/#94 and authentication-wiring blockers are
not current blanket blockers for security testing.

Complete cross-module authorization, deleted-account behavior,
physical erasure, production HTTPS, deployment configuration
and release-wide security acceptance remain outside this focused
validation. No production security certification is claimed.

Base: `origin/dev` `662e3b3`. Evidence only; no application code changed. Terms:
**Mounted** = reachable through `app.main:create_app()` on dev. **Isolated** = router or factory exists in a pending PR or unmerged stack but is not mounted on dev. Isolated rows come from source reading and the PR's own tests; they are not verified at runtime.

## 0. Environment

| Item | Value |
|---|---|
| OS / Python | Windows 11, CPython 3.13.17 |
| Dependencies | exactly the versions in `backend/uv.lock` (fastapi 0.162.7, starlette 1.10.0, pydantic 2.14.3, pytest 9.2.0, pytest-asyncio 1.5.0, anyio 4.16.0, httpx2 2.16.2, ruff 0.17.5), installed with `pip --no-deps` because `uv` is not available here |
| Left out | `uvloop`, `httptools`, `watchfiles` (extras of `uvicorn[standard]`; they do not build on Windows and no test imports them) |
| Not run | PostgreSQL tests (6 skipped: no disposable database in this run) |
| Earlier evidence | the first D4 run used FastAPI 0.167.0 and is superseded by the results below |

## 1. Historical mounted-route evidence (662e3b3)

`authenticate()` on dev returns no user, so every protected route answers 401 today. The tests in `tests/backend/unit/test_mounted_authorization.py` replace that one dependency with synthetic users and run the real `create_app()` routes, so the role and ownership rules behind it are exercised. Route discovery walks `app.routes` into FastAPI's included-router wrappers, is compared with the OpenAPI paths, rejects duplicates and fixes the total at 11 routes, so a new route fails the suite until it is classified.

| Route | Authentication | Role / rule | Demonstrated by tests |
|---|---|---|---|
| GET /health | none | public | listed as public |
| GET /opportunities/{id} | optional | published: anyone; draft: owner only | draft 404 for anonymous, other owner, **student**, admin |
| POST /opportunities | required | role `owner`, verified | anonymous 401; suspended 403 `account_suspended`; student and admin 403 `forbidden`; unverified owner 403 `not_verified` |
| GET /opportunities/mine | required | own opportunities only | anonymous 401; suspended 403; other owner, student and admin see an empty list |
| PATCH /opportunities/{id} | required | role `owner` and the opportunity's owner | other owner 403 `not_owner`; student and admin 403 `forbidden`; title unchanged afterwards |
| POST /opportunities/{id}/publish, close, reopen, archive | required | role `owner` and the opportunity's owner | other owner 403 `not_owner`; student and admin 403 `forbidden`; status unchanged afterwards (4 actions x 3 actors) |
| GET /eligibility/opportunities | required | role `student` | owner and admin 403 `forbidden`; suspended 403 |
| POST /ai-search/runs | required | verified student | owner and admin 403 `forbidden`; unverified student 403 `not_verified`; suspended 403 |

Also tested: denial bodies do not echo request data; all denials use the unified `{"error": {...}}` format.
Not tested, source-only: a suspended user reading a published opportunity is treated as a visitor (`get_optional_user`). Opportunities without storage answer 503 `not_configured` (pending #68).
Observed behaviour: request bodies are validated before role checks in the service, so a wrong-role caller sending an invalid body gets 422, not 403. No data is disclosed; noted for owners of the opportunities API.

### Review update — December 16

The current dev additionally mounts the following routes. These classifications are from source and reviewer evidence; this update does not claim a new test run. Route enumeration now compares against OpenAPI without a fixed total.

| Route | Authentication | Rule |
|---|---|---|
| POST /auth/verify | public | Email token verification before login |
| POST /auth/verify/resend | required | Current user |
| POST /chat/conversations | required | Verified student |
| POST /chat/messages | required | Verified student |
| GET /chat/conversations/{conversation_id} | required | Verified student; own conversation |
| POST /opportunities/{opportunity_id}/candidate-ranking | required | Verified owner; own opportunity |

#146 resolved #119; the seven historical strict xfails are now normal regression tests. #94 also merged. The five board GET routes are now mounted after #70/#71 and classified as public reads (FR-46), as agreed with Yavuz. Thread lists and post details retain optional-user checks. All board mutations remain protected. GET /knowledge-search (#111) and GET /institutions (#166) are now mounted and explicitly public.

### Review update — December 18

After #129, Swagger UI and its OAuth2 redirect are explicit public GET routes (`/docs` and `/docs/oauth2-redirect`) excluded from OpenAPI. The authorization inventory classifies these exact method/path pairs separately, checks that no other APIRoute is hidden from OpenAPI, and verifies both pages remain accessible anonymously and to suspended users. Protected API checks remain unchanged. Current-dev CI validation is pending. The first synchronized run (50357860008) reported 950 passed, 86 skipped and 11 failures caused by the five newly mounted public board reads. The explicit inventory correction is pending fresh CI.

### Review update — December 18 (after #166)

Synced with dev `969c68b`. GET /knowledge-search is public (FR-52); GET /institutions is public and returns institution IDs and names. Both are explicitly classified in the mounted-route test. Applications and interest-request routes are protected by `get_current_user`; existing anonymous and suspended-user checks extend to them automatically. These are source classifications; fresh CI is required, not a claim of end-to-end authorization.

## 2. Historically not mounted on dev (source review and the PR's own tests only)

| Area (PR) | Routes | Rules found in source | Status |
|---|---|---|---|
| Applications, interest requests, boards, knowledge search (#111 chain) | /applications*, /interest-requests*, /boards*, /posts*, /knowledge-search | only students apply; verified students; owner/sender/receiver checks; 404 for non-parties; self-vote refused | Isolated; 441 passed |
| Profile and CV (#114, draft) | /profiles/me, /profiles/me/cv[/consent, /summary] | verified student, "me" paths only, `Cache-Control: no-store`, PDF worker with isolated environment | Isolated; see section 5 |
| Candidate ranking (#117) | POST /opportunities/{id}/candidate-ranking | verified owner; prompt uses aliases, no name, e-mail or id | Isolated; 321 passed |
| Chat (#95) | /chat/messages, /chat/conversations/{id} | chat student | Isolated; 359 passed |
| Discovery (#126) | /discovery/* | separate app | Isolated; 820 passed |
| Credits (#115, #127, #88) | GET /credits/ai-allowance | own balance | Isolated; 330 passed |
| University import admin (#63) | /admin/university-import/runs[/{id}] | router-level `require_admin` (`admin_api.py:88-95`), 403 `forbidden` otherwise | Factory not mounted in `main.py`; 333 passed |
| Our runtime stack `50180d7` | /auth/*, /admin/*, /reports, /verification-requests, /ai-usage, /notifications | bearer-session resolver via `app.state.auth_service_factory` (503 if absent); admin and moderation checks; notifications scoped to recipient | Unmerged; 822 passed, 1 skipped; account deletion unmounted |

The PR test counts in this section were run earlier on FastAPI 0.167 and have **not** been repeated on the locked environment, except #114's worker test (section 5).

## 3. Findings

Confirmed = reproduced by a test or read directly in code. Predicted = follows from the source but needs integration to happen.

| # | Finding | Status | Severity | Owner |
|---|---|---|---|---|
| F1 | #119: LLM retries resend the model's raw invalid reply to the provider (`backend/app/ai/llm.py` lines 118-124, `_attempts`). Also, `_short()` (lines 133-139) puts the error location and message into the retry feedback and into `AIResponseError`; a dict key from the reply, or a custom validator message, reaches both. | Confirmed by 7 strict xfail tests | Medium (privacy, NFR-07) | Ahmedsaid3 (assignee of #119, shared gateway); Yusuf coordinates CV-specific use |
| F2 | Dev has no authentication source; every protected route is 401. The session resolver exists only in the unmerged stack. | Confirmed | Integration blocker | Najib (merge order) |
| F3a | Account deletion would hit foreign keys without `ON DELETE` on `credit_question_boosts.asker_id`, `credit_cv_runs.user_id` and `credit_notification_outbox.recipient_id` once the credits migration (#115, `credit_ledger.up.sql` lines 34, 42, 58) is applied. See section 3a. | Predicted (not reproducible: deletion unmounted, credits not composed, no PostgreSQL) | Medium (privacy/erasure) | Amr (credits) with Najib (deletion) |
| F3b | Account erasure is an incomplete, documented lifecycle capability, not completed erasure functionality. Deletion returns 201 `deleted` only when no file object was queued and 202 `deletion_in_progress` otherwise; the file-erasure worker step does not run, no storage adapter exists, there is no status polling, and the router is unmounted. Physical erasure is not complete (`docs/account-deletion.md`). | Confirmed (source and `docs/account-deletion.md`) | Info (known gap, gated) | Najib |
| F4 | CV controls in #114 (no-store, "me" only, isolated worker) | No defect at source level; not runtime-verified | - | Yusuf |
| F5 | Usage logs hold only feature, kind, model, ok, attempts, tokens, seconds; the usage record contains no prompt or reply (test) | Confirmed clean | - | Ahmedsaid3 |
| F6 | Ranking prompt uses aliases | Source review only | - | Yusuf |

Refuted during D4: that #63 admin routes lack a role check. They have one.
Correction of the first D4 matrix: #119 is owned by Ahmedsaid3, not Yusuf; "at least 11 protected routes" was wrong (11 routes, 9 protected); student draft visibility and wrong-role mutations are now actually tested.

### 3a. Account deletion and the credit tables

Confirmed from source (`50180d7`, `backend/app/auth/deletion.py`):
- `_erase_locked` runs everything in one transaction. After the admin and owner blocks (lines 169-172) and pending outbox events, it calls the required `prepare` adapter (line 187), then `DELETE FROM users WHERE id=:uid` (line 193). The comment above line 187 says there is no default planner: module owners must remove or retain their rows in `prepare`.
- Any `SQLAlchemyError` is turned into 503 `deletion_unavailable` (lines 153-155); a blocked deletion is 409 `deletion_blocked`.
- Return value: `"deletion_in_progress" if objects else "deleted"` (line 201).

Confirmed from source (#115 `a6bd5d3`):

| Table | Column | Foreign key behaviour |
|---|---|---|
| credit_accounts | user_id | `ON DELETE SET NULL` (`credit_ledger.up.sql:3`) |
| ai_monthly_usage | user_id | `ON DELETE CASCADE` (`credit_allowance.up.sql:2`) |
| credit_question_boosts | asker_id | none (`credit_ledger.up.sql:34`) |
| credit_cv_runs | user_id | none (`:42`) |
| credit_notification_outbox | recipient_id | none (`:58`) |

Predicted: with default `NO ACTION`, a user who has any row in the last three tables makes `DELETE FROM users` fail; the transaction rolls back and the caller sees 503 instead of a controlled outcome. This happens only if the credits module's `prepare` step does not first delete or anonymise those rows. No `prepare` implementation for credits exists in any inspected branch. Not a defect on dev, because neither deletion nor the credits tables are mounted or migrated.

## 4. Not executable now

| Check | Blocked by |
|---|---|
| Owner-state rules against PostgreSQL | #68 (opportunities PostgreSQL, migration 002) |
| AI search end to end with fakes | #94 (#82 test automation waits on it) |
| Cross-user checks for applications, boards, CV, credits, notifications at runtime | not mounted; teammate repositories need `Database.session()/transaction()` (our `db.py` lacks them); migrations 003-010 are teammate-owned |
| Deleted-account session behaviour on the mounted app | resolver only in the unmerged stack |
| Account erasure end to end, F3a reproduction | deletion unmounted; credits not composed; needs PostgreSQL and a credits `prepare` step |
| Notification exposure through the mounted API | stack unmerged; delivery worker disabled |
| Production HTTPS | pending; local acceptance only |

## 5. Test results (locked environment, section 0)

| Target | Result |
|---|---|
| dev `662e3b3` plus this branch, `tests/backend` | 595 passed, 6 skipped (PostgreSQL), 7 xfailed (#119) |
| `test_mounted_authorization.py` | 45 passed |
| `test_ai_retry_privacy.py` | 3 passed, 7 strict xfailed |
| ruff check and format on `tests/backend` | clean |
| #114 `343c75a`, `test_cv_pdf_worker.py`, dependencies from its own `uv.lock` | 15 passed, 1 skipped (Linux resource limits) when the interpreter path has no "Python" in it; **fails** `test_worker_does_not_inherit_application_secrets` when it does (reproduced with a venv in a directory named `PythonVenv`) |

The xfail tests use `strict=True, raises=AssertionError`: a crash or a changed gateway signature fails the suite rather than passing as the expected privacy failure, and a fix shows up as XPASS and must remove the marker. Each xfail has a passing sibling that proves the retry really happens.

#114 worker test. The test (`test_cv_pdf_worker.py:190-196`) asserts `b"Python" not in json.dumps(args)`, meant to show the PDF content (`make_pdf("Python")`) is not on the command line. `args` also holds `sys.executable`, so any interpreter path containing "Python" (the Windows installer default) breaks it. A suggested change, checked in a scratch checkout (15 passed with the "Python" path), leaves the environment checks (`LLM_API_KEY`, `DATABASE_URL`, `stdout`, `stderr`) untouched and asserts the command line exactly, which is stricter:

```python
command = args[0]
assert command[1:] == ["-E", "-B", "-m", "app.profiles.cv_pdf_worker"]
assert b"Python" not in json.dumps(command[1:]).encode()
assert "input" in kwargs
```

This branch does not change #114.

## 6. Next actions

See `docs/security/d4-owner-followups.md` for messages and the actionable-versus-blocked split.
