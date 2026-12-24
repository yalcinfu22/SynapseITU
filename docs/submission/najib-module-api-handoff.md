# Owned modules — integration and API handoff (WBS-1.1, 2.2, 12.1 / 16.6)

## Current dev route handoff — 24 December 2026

The candidate inventory below is historical. At dev `88c8dc8`, `backend/app/main.py` mounts auth and verification, password reset, data export, profile/CV, application/interest, board, search and AI routes. With configured database and auth it also mounts admin users/settings/audit, AI usage and the recipient inbox. Moderation and notification producers require their explicit flags; notification delivery additionally needs its worker. The demo setup enables these on loopback; base defaults stay disabled. Account deletion #179 is not mounted. Use configured OpenAPI for an exact route inventory.

Frontend auth, administration and inbox pages from #105–107 are merged. Use #211/#285 for current bilingual navigation and screenshots. #146 resolved #119's dynamic retry privacy finding, and #130 adds configured-route authorization regressions. Password reset and data export have migrated runtime tests; final delivery, provider retention and full erasure acceptance are pending.

Historical API snapshot: dev `b5653e4`, 12 December 2026; current delivery references below. For Furkan's root README/OpenAPI work (#148) and Yusuf's user guide. This is candidate documentation, not a claim that the routes below exist in dev. Canonical contracts remain the released Design Specification and generated OpenAPI after mounting. Do not copy draft endpoints into the public live API list prematurely.

## Running and inspecting the baseline

Follow the root README for pinned Python 3.13.6, uv 0.13.0 and Node 22. From backend: `uv sync --locked --all-groups --python 3.13.6`, then `uv run --locked uvicorn app.main:app`. Inspect `/health`, `/docs`, `/openapi.json` locally. At the historical dev snapshot, main.py mounts opportunities, eligibility and AI search, but the auth dependency returns no user and runtime repositories/services are not configured. Protected requests fail 401 and public storage-backed reads fail 503; no auth/admin/notification router is mounted. #148 documents the baseline. Do not use loopback HTTP as evidence for the demo HTTPS requirement.

## Candidate endpoints (source inspection, not mounted)

| Module / source | Method and path | Authorization / contract summary |
|---|---|---|
| Auth #133 at 39264b3 | POST /auth/registrations | Validated browser request; registration and verification delivery handoff; not verified live |
| Auth #133 | POST /auth/sessions; POST /auth/sessions/refresh | Credential verification, rotated refresh and validated browser transport; no automatic POST replay |
| Auth #133 | GET /auth/sessions/me; DELETE /auth/sessions/current | Current session identity/no-store; logout revocation scope requires D1 confirmation |
| Auth #133 | POST /auth/password-resets; POST /auth/password-resets/complete | Validated browser recovery request and completion; delivery and storage gated |
| Admin #134 at bb48f76 | GET /admin/users; PATCH /admin/users/{user_id}/role; PATCH /admin/users/{user_id}/suspension | Active Admin; core user administration and audit |
| Admin #134 | GET /admin/settings; PATCH /admin/settings/{key} | Admin-only settings, feature switches and audit; actual feature consumers must be wired |
| Admin #134 | GET /admin/audit-events; GET /admin/audit-events/{event_id} | Admin-only read access; private content/cache controls to verify in mounted runtime |
| Notifications #135 at 763c863 | GET /notifications; GET /notifications/unread-count; PUT /notifications/{notification_id}/read | Current recipient only, private/no-store; no cross-account access |
| Notifications #135 | GET /notifications/preferences; PUT /notifications/preferences/{category} | Current recipient only; per-category preferences |

The candidate resolver #131 is a migration-independent fail-closed seam, not a configured authentication provider. #132 adds a local-development CORS helper with explicit loopback origin, not global production CORS. Both #132 and #133 contain the shared browser transport file; retain one canonical copy. Account deletion, verification completion, moderation, manual verification, admin import status/usage operations, producer adapters and delivery worker must be reconciled with the original stack and owners before advertising full functionality. Do not guess routes for absent factories. Shared DB compatibility e722011 is based on #70, not a competing engine; no migration numbers are agreed for our SQL drafts.

## Frontend candidates and user guide material

- #105: /register, /login, /forgot-password, /reset-password, /account; authenticated AI-search handoff in /most-fitting. User must explicitly retry a failed AI run. Logout and account change retire private state. No real mail/erasure claim.
- #106: /administration, /administration/users, /administration/settings, /administration/audit, /administration/moderation. Admin-only; moderation requires separate runtime delivery. No stale follow-up after logout or role change.
- #107: /inbox, /inbox/preferences. Recipient-only read state and preferences; badge update after authorized writes. No promise that disabled or unmounted producers generate events.

After integration, a teammate who did not author these modules should run the agreed local Compose instructions on a disposable synthetic database, inspect mounted OpenAPI and check bilingual navigation, denial states and each workflow in E01/E02/E03/E06/E09. Never put real passwords, cookies, CVs, SMTP credentials or provider tokens in screenshots/logs. Record the actual integrated SHA and runtime route inventory. Final root README and full three-role user guide stay with their lead owners.


## Published frontend handoff — 13 December 2026

The following are reviewed delivery candidates on existing PR branches, not routes confirmed live on dev `6ec2afc1`.

| PR | Published head | Handoff note |
|---|---|---|
| #105 | `ea5bea00283b9cac8bc8a59f90ed675f1bd67219` | Auth navigation, bilingual/focusable authorization fallback, transient refresh recovery without duplicate AI POST. |
| #106 | `16763f7e0e27c5beb244c21504b8ba7c9f176115` | Stacked on #105; applied-filter pagination and identity-fenced admin/moderation continuations. |
| #107 | `a926284f3229617320c96369ce618403c13cc008` | Stacked on #106; uncertainty blocks pagination, authoritative Reload/full reload without mutation replay. |

#105 CI passed; #106/#107 have reported local suites and mounted Chromium against separate B09-B2 reference backend, not normal dev-target CI yet. #131–135 retain their independent source scopes and reviewed migration/runtime prerequisites. #94/#121 are merged; no auth/admin/notification backend activation or new route publication is inferred. D1 logout, institutional verification/delivery, authorized notification routes and final integrated OpenAPI/HTTPS remain gates. Do not expose real account data or secrets in the user guide.
