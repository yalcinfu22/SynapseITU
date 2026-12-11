# Endpoint authorization and privacy matrix (D4)

Base: `origin/dev` `662e3b3`. Evidence only; no application code changed. Status words:
**Mounted** = reachable through `app.main:app` on dev. **Isolated** = router or factory exists in a pending PR or unmerged stack but is not mounted on dev. Nothing marked Isolated is claimed as verified at runtime.

## 1. Mounted on dev (tested in `tests/backend/unit/test_mounted_authorization.py`)

`authenticate()` on dev returns no user, so every protected route answers 401 today. The tests override that one dependency with synthetic users to exercise the rules behind it.

| Route | Authentication | Role / rule | Ownership | Suspended | Verified |
|---|---|---|---|---|---|
| GET /health | none | public | - | - | public |
| GET /opportunities/{id} | optional | published is public; drafts only to the owner | owner | treated as visitor | drafts 404 to anonymous, other student, other owner |
| POST /opportunities | required | owner role | creator | 403 account_suspended | 401 anonymous, 403 suspended |
| GET /opportunities/mine | required | own rows only | owner | 403 | other accounts' drafts never listed |
| PATCH /opportunities/{id} | required | owner | owner only | 403 | intruder refused |
| POST /opportunities/{id}/publish, close, reopen, archive | required | owner | owner only | 403 | other owner, student and admin refused (403) |
| GET /eligibility/opportunities | required | student only | self | 403 | owner and admin 403 forbidden |
| POST /ai-search/runs | required | verified student | self | 403 | unverified 403 not_verified; owner and admin 403 |

Denial bodies do not echo request data (tested). Opportunities without storage answer 503 not_configured (pending #68). A test also fails if a route is mounted without a named authentication rule.

## 2. Not mounted on dev (source review and PR test runs only)

| Area (PR) | Routes | Rules found in source | Status |
|---|---|---|---|
| Applications, interest requests, boards, knowledge search (#111 chain) | /applications*, /interest-requests*, /boards*, /posts*, /knowledge-search | only students apply; verified students; owner/sender/receiver checks; 404 for non-parties; self-vote refused | Isolated; 441 passed |
| Profile and CV (#114, draft) | /profiles/me, /profiles/me/cv[/consent, /summary] | verified student, "me" paths only, `Cache-Control: no-store`, PDF worker with isolated environment | Isolated; see section 5 |
| Candidate ranking (#117) | POST /opportunities/{id}/candidate-ranking | verified owner; prompt uses aliases, no name, e-mail or id | Isolated; 321 passed |
| Chat (#95) | /chat/messages, /chat/conversations/{id} | chat student | Isolated; 359 passed |
| Discovery (#126) | /discovery/* | separate app | Isolated; 820 passed |
| Credits (#115, #127, #88) | GET /credits/ai-allowance | own balance | Isolated; 330 passed |
| University import admin (#63) | /admin/university-import/runs[/{id}] | router-level `require_admin` (403 forbidden for non-admin) | Factory not mounted in `main.py`; 333 passed |
| Our runtime stack `50180d7` | /auth/*, /admin/*, /reports, /verification-requests, /ai-usage, /notifications | bearer-session resolver via `app.state.auth_service_factory` (503 if absent); admin and moderation checks; notifications scoped to recipient | Unmerged; 822 passed, 1 skipped; account deletion deliberately unmounted |

## 3. Findings

| # | Finding | Severity | Owner | Evidence |
|---|---|---|---|---|
| F1 | #119: the LLM retry resends the raw invalid model reply (may contain CV-derived text) to the provider | Medium (privacy, NFR-07) | Yusuf (shared gateway) | `backend/app/ai/llm.py` `_attempts`; strict xfail test in `test_ai_retry_privacy.py` flips when fixed |
| F2 | Dev has no authentication source; all protected routes are 401 | Info, integration blocker | auth stack (Najib) merge order | tests above; resolver exists only in the unmerged stack |
| F3 | Account erasure: credit tables hold FKs without ON DELETE, so erasure would give 503 instead of a controlled 409; completion-status gap in `_erase_locked`; endpoint unmounted | Medium (privacy), not reachable today | credits owner and Najib | earlier source inspection; not executable until credits are composed |
| F4 | CV controls in #114 (no-store, "me" only, isolated worker) | no defect at source level | Yusuf | not runtime-verified |
| F5 | Logs record only feature, kind, model, ok, attempts, tokens, seconds; errors log only the exception type; `AIResponseError` text has no values | no defect | Yusuf | passing tests in `test_ai_retry_privacy.py` |
| F6 | Ranking prompt minimization by alias | no defect | Yusuf | source review |

Refuted during D4: that #63 admin routes lack a role check. They have one.

## 4. Not executable now

| Check | Blocked by |
|---|---|
| Owner-state rules against PostgreSQL | #68 (opportunities PostgreSQL, migration 002) |
| AI search end to end with fakes | #94 (#82 test automation waits on it) |
| Cross-user checks for applications, boards, CV, credits, notifications at runtime | not mounted; teammate repositories need `Database.session()/transaction()` (our `db.py` lacks them); migrations 003-010 are teammate-owned |
| Deleted-account session behaviour on the mounted app | resolver only in the unmerged stack |
| Account erasure end to end | endpoint unmounted; credits not composed |
| Notification exposure through the mounted API | stack unmerged; delivery worker disabled |
| Production HTTPS | pending; local acceptance only |

## 5. Test results

Local scratch environment, FastAPI 0.167 (locked 0.162.7), non-database tests.

| Target | Result |
|---|---|
| dev `662e3b3` plus this branch | 589 passed, 1 xfailed (#119) |
| new `test_mounted_authorization.py` | 40 passed |
| new `test_ai_retry_privacy.py` | 2 passed, 1 xfailed |
| #111 `9044c24`, #117 `5829a14`, #95 `0df0e30`, #126 `ead32e0`, #115 `a6bd5d3`, #63 `abd46f9` | 441, 321, 359, 820, 330, 333 passed |
| stack `50180d7` | 822 passed, 1 skipped |
| #114 `343c75a` | 1157 passed, 7 skipped, 1 failed: `test_worker_does_not_inherit_application_secrets` asserts `b"Python" not in argv` and my Windows interpreter path contains "Python". Environmental brittleness, not a defect. |

## 6. Next actions

1. Yusuf: stop resending the raw reply (#119), then remove the xfail marker.
2. Merge order: #68 and #94, then the auth runtime seam. Then extend `test_mounted_authorization.py` to each newly mounted router.
3. Credits owner: define erasure order or ON DELETE behaviour before account deletion is mounted.
4. Yusuf: loosen the "Python" assertion in the #114 worker test.
