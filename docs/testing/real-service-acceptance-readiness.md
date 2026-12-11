# Real-service acceptance readiness (D5)

Base: `origin/dev` `662e3b3`. Evidence only; no application code changed. The scenarios are Amr's E01-E10 and MC criteria in #99 (`3ee51fa`, `docs/testing/TestSpecification.md`). #99 says a scenario is passed only after its complete workflow runs on the integrated deployment, and that tests with injected authentication or provider fakes are component evidence. This document follows that rule: **nothing below is marked passed for release.**

Definitions. *Real service* = real FastAPI runtime, real PostgreSQL (pgvector image from `compose.yml`), real Next.js server, synthetic data. *Rehearsal* = real services on an unmerged branch of ours. *Mounted on dev* = reachable through `create_app()` on dev; see the D4 matrix.

## 1. Existing evidence

| Evidence | What ran | Limits |
|---|---|---|
| Browser acceptance, `najib/browser-acceptance-rehearsal` `2ccb8e9`, CI run 48790260107 (success) | Real FastAPI runtime on a fresh synthetic PostgreSQL seeded with #71's boards schema, real Next.js dev server, headless browser. Covers browser CORS and cookies, login and current user, notification inbox, unread count, read state and preferences, refresh rotation and logout, unauthorized/non-admin/suspended rejections, origin and CSRF enforcement, admin settings, feature switch, audit and user list, lost-response handling, moderation queue, filters, confirmed hide, dismissal and student denial | Our unmerged stack on a rehearsal branch, not the integrated release candidate; no applications, CV, credits, AI or import |
| PostgreSQL integration, `50180d7` stack | `tests/backend/integration/test_{auth,admin,moderation,runtime,delivery,notification_producer,opportunity,account_erasure}_storage.py` against disposable PostgreSQL in CI | Unmerged; runtime tests compose only our modules |
| Credit and notification rehearsal, `najib/credit-notification-rehearsal` `db72d34`, run 48794265931 | 31 PostgreSQL tests, 0 skips (ledger, replay, outbox) | Database level; no HTTP route and the credits module is not mounted |
| Backend acceptance on dev (`tests/backend/acceptance/*`) | Eligibility, opportunity and AI-search scenarios | Injected authentication and in-memory repositories or fakes: **component evidence only** |
| Security CI (D3, run 48840137719 at `ac731fa`) | Locked dependency audits, passive ZAP on isolated public surfaces | Feeds E09 only |

## 2. Scenario matrix

Status: **V** = real-service evidence exists on a rehearsal branch (partial, not release-passed); **X** = executable now; **B** = integration-blocked (code exists, unmerged or unmounted); **M** = implementation missing. "Gherkin" = Requirements Specification acceptance criteria (217 in the v1.1 review candidate, PR #122); the E-row lists the FR IDs they trace to.

| Case | Requirements | Part | Status | Owner(s) | Needs |
|---|---|---|---|---|---|
| E01 register, verify, CV, apply | FR-01-09, 17-19, 25-27, 30-33, 35-37, 70, 71, 73 | registration, sessions, password rules (FR-70), roles, suspension | B (V for sessions/roles in rehearsal) | Najib | auth stack merge |
| | | institutional e-mail verification | B | Najib | stack merge, mail adapter, migrations |
| | | CV consent, private PDF (FR-17-19, FR-71) | B | yusufkrkz (#114, draft) | #114 mounted, migration slot, auth seam |
| | | publish and find opportunity | B | Aksaka56 (#68), dev code | #68, migration 002 |
| | | apply, owner decision, duplicates | B | Aksaka56 (#73, #74) | migrations, auth seam, #68 |
| E02 moderation and credits | FR-10, 13, 16, 46-51, 56-59, 72 | boards, posts, votes, accepted answer | B | Aksaka56 (#70, #71) | migration slots, auth seam |
| | | report and admin resolution, other roles denied | V (moderation UI against #71 schema) | Najib | #71 merged, stack merge |
| | | credit award, balanced transactions, boost payout and refund, FR-72 tie rules | B (V at database level) | amrtaweel12 (#88, #115, #127) | credits composed, community events adapter, migrations |
| E03 manual verification | FR-02-04, 11-13 | mail failure to manual request, admin decision, audit | B | Najib | stack merge, delivery migrations |
| E04 CV and shared allowance | FR-14-15, 21-24, 38-39, 42-43, 59-60 | grounded CV summary | B | yusufkrkz (#114, core merged on dev) | route mounting |
| | | AI ranked search | B | yalcinfu22 (#94); Najib (#82) | #94, real LLM and embedding service (Ollama) |
| | | allowance, charge, refund | B | amrtaweel12 | credits composed |
| | | CV Adaptor flow | M (core only in #124, no routes) | yusufkrkz | routes and UI |
| | | owner candidate ranking | B (#117, part 1 of 2) | Ahmedsaid3 | part 2, mounting |
| E05 search, discovery, chatbot | FR-35-43, 52-54, 59 | eligibility search | B | yalcinfu22 | #68 storage, auth seam |
| | | knowledge search | B | Aksaka56 (#111) | migrations, embedding service |
| | | discovery | B | yusufkrkz (#126) | mounting |
| | | chatbot Turkish and English, citations | B | Ahmedsaid3 (#92, #93, #95) | chain merge, LLM service |
| E06 notifications | FR-61-63 | inbox, read state, preferences, replay without duplicates | V (rehearsal) | Najib | stack merge |
| | | application, answer, interest and deadline events | B; deadline scanning M by decision (disabled, audience policy open) | Najib, Aksaka56 | producers wired to #73/#74/#70, delivery migrations |
| E07 import and admin status | FR-65-69, NFR-18-19 | dummy source import, retries, provenance | B (#63 isolated) | amrtaweel12 | migration slot, `Database` wiring, Alembic revisions 001-007 |
| | | admin run and source details | B (router has `require_admin`, unmounted) | amrtaweel12 | request-scoped DB and auth seam |
| E08 deployment and recovery | NFR-04, 20-21, 27 | frontend and backend health smoke | **X (run, local HTTP)** | amrtaweel12 (script), Najib | demo HTTPS for release |
| | | single Alembic head, restore into disposable database | B | Najib, Amr | Docker or PostgreSQL with pgvector, migrations 003-010 |
| | | uptime, backups, branch protection | M (team and environment items) | team | demo deployment |
| E09 security, privacy, AI quality | NFR-01-03, 05-07, 22-26 | role boundaries (mounted routes) | V (D4: 45 tests, locked environment) | Najib | |
| | | tokens, hashing, rotation, revocation | V (stack rehearsal) | Najib | stack merge |
| | | dependency audit, ZAP | V (D3, run 48840137719); frontend CSP finding open | Najib | PR #129 |
| | | prompt/log redaction, schema validation | B: #119 open | Ahmedsaid3 | #119 fix |
| | | deletion, erasure | M (incomplete lifecycle: router unmounted, file worker gated, credit FKs predicted to block) | Najib, Amr, yusufkrkz | retention rules |
| | | NFR-26 labelled evaluation | V local (Furkan, 8 Dec, `fb86920`, precision@5 0.967); hosted run pending | Furkan | provider settings |
| E10 performance, usability, localisation | NFR-08-17 | load, Lighthouse, 375/1366 px, SUS, both languages | B: frontends #105-107 are drafts | Najib (frontend), team | integrated deployment; SUS needs real users |

The MC criteria follow the same status as their scenario (MC-01/02 are V in rehearsal; MC-03-07, 12-14 need the integrated deployment).

## 3. Executed in this run

Disposable environment: one throwaway uvicorn process (`create_app()` of dev `662e3b3`, locked dependencies from `backend/uv.lock`, Python 3.13.17, Windows 11) on 127.0.0.1:8300 and one `next start` of the dev frontend build on 127.0.0.1:3300. No database, no credentials, no data. Both processes were stopped afterwards by port.

| Check | Command | Result |
|---|---|---|
| E08 health smoke (positive) | `bash smoke_deployment.sh http://127.0.0.1:8300 http://127.0.0.1:3300` (script from #99 `3ee51fa`, unchanged) | PASS: backend health, PASS: frontend health, exit 0 |
| E08 health smoke (negative control) | same script with the backend URL given as the frontend | exit 1 (404, no JSON), so the script does reject a wrong service |
| Protected route on the real server | `GET /opportunities/mine`, `GET /eligibility/opportunities` | 401 `not_authenticated`, as in D4 |

Notes. The script needs `python3`; on this Windows machine a one-line wrapper to the installed Python was put first on `PATH`. This covers the health part of E08 over loopback HTTP only: not demo HTTPS, not the Alembic head or restore check, not uptime. It is not a release pass.

Nothing else is executable now. This machine has no Docker and no PostgreSQL with pgvector (the baseline migration runs `CREATE EXTENSION vector`), and dev mounts only opportunities, eligibility and AI search, which need storage (#68) and an authentication source that dev does not yet have. Scenarios not run were not simulated with mocks.

## 4. Minimum integration sequence

1. **#68** (opportunities in PostgreSQL, migration 002) and **#94** (AI search fakes), already reviewable, unblock E01 listing, E05 eligibility and the #82 BDD run.
2. **Authentication stack** (ours): supplies the `authenticate` session seam, `Database.session()/transaction()`, notifications, admin and moderation. Teammate routes cannot be reached by a real user before this.
3. **Migration slots 003-010** allocated by the team in dependency order: boards (#70, #71), applications and interests (#73, #74), profile and CV (#114), credits (#88, #115, #127), then our drafts.
4. **Mount behind the seam, in this order:** applications (#73, #74), boards (#70, #71), profile and CV (#114), credits and allowance (#115, #127), knowledge search (#111), discovery (#126), candidate ranking (#117, #119 first), chat (#92, #93, #95), import admin (#63).
5. **Real AI services in the composition:** Ollama LLM and embedding (compose profile exists), not fakes, for E04, E05 and MC-04-06, 12.
6. **Frontends** (#105-107) and a demo deployment with HTTPS for E08, E10 and MC-07-09, 14.
7. Run E01-E10 on that deployment; only then record "passed" in the Test Specification.

Missing implementation to schedule: CV Adaptor routes and UI (#124 is core only), candidate-ranking part 2, deadline scanning (disabled by decision), account erasure lifecycle (F3).

## 5. Requests for Amr (drafts, not sent)

1. Keep every "Latest release result" as Pending. I propose a separate "Rehearsal evidence" column in #99 that links the runs in section 1, so partial real-service evidence is visible without counting as a pass.
2. Credits (#88, #115, #127): which community-events and CV-run adapters will compose the module, and who owns the migration slot, so E02 and E04 can be scheduled. Also the retention rule for the three credit foreign keys that lack `ON DELETE` (D4 F3a).
3. #63 import: which migration slot and which request-scoped database wiring will mount the admin router, so E07 can run against Alembic revisions 001-007.
4. `smoke_deployment.sh` calls `python3`; please mention that for Windows machines or use `python` fallback.
5. Please confirm the demo-deployment date and whether Docker with pgvector will be available for E08's restore check.
6. Confirm which Gherkin criteria in the v1.1 requirements candidate (PR #122) you want each E-row traced to; I mapped by FR range only.
