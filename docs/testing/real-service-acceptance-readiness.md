# Real-service acceptance readiness (D5)

Historical base: `origin/dev` `662e3b3`. Latest delivery update: section 9. Evidence only; no application code, workflow or target changed. Scenarios, steps and targets are quoted from Amr's `docs/testing/TestSpecification.md` in #99 at `3ee51fa`, which keeps **every release result Pending** and marks a scenario passed only after its complete workflow runs on the integrated deployment. **No row below is a release pass.** The submission target of 21 December 2026 is unchanged.

## 1. Classes of evidence

| Class | Meaning | Counts toward release? |
|---|---|---|
| **C** Component | Unit and acceptance tests with injected authentication, in-memory repositories, fakes or doubles. Includes dev's `tests/backend/acceptance/*` and the D4 route-authorization and privacy tests (`1d1b0d43`). | No (#99: component evidence) |
| **D** Database integration | Real PostgreSQL (pgvector image) in CI, no browser and often no HTTP: `50180d7` stack storage tests, credit rehearsal run 48794265931 at `db72d34` (31 tests, 0 skips). Unmerged branches. | No |
| **B** Browser rehearsal | Real FastAPI runtime, disposable synthetic PostgreSQL, real Next.js server and headless browser: run 48790260107 at `2ccb8e9` (login and cookies, CORS, notifications, refresh/logout, unauthorized access, origin enforcement, admin settings and audit, moderation). Unmerged stack, our modules only. | No |
| **R** Integrated release acceptance | Complete workflow on the integrated deployment using the approved local setup (HTTPS not applicable locally). | Yes. **None exists.** |

Status per step: **B-blk** integration-blocked (code exists, unmerged or unmounted), **MISS** implementation missing or decision open, **LOCAL** executed in this run (section 4), **EV** class B/D evidence exists for part of it.

## 2. E01-E10, step by step (historical baseline; see section 9 for current evidence)

| Case | Step in the Test Specification | Evidence now | Status | Owner | Needs |
|---|---|---|---|---|---|
| E01 | Register student; reject duplicate email and password under 10 characters (FR-70) | C (password policy and Argon2id on dev, `passwords.py`); D (stack auth storage) | B-blk | Najib | auth stack, migrations |
| | Verify institutional e-mail | C, D (stack) | B-blk | Najib | stack, mail adapter |
| | CV consent; PDF CV up to 10 MB is private | C (#114 tests) | B-blk | yusufkrkz | #114 mounted, migration slot, auth seam |
| | Replace or delete a CV removes old file and summary (FR-71) | C (#114) | B-blk | yusufkrkz | file-erasure worker is gated; storage adapter and retention rule missing |
| | Eligible profile; find open opportunity | C (dev acceptance, in-memory) | B-blk | Aksaka56 | #68 (PostgreSQL, migration 002) |
| | Apply; owner sees and accepts | C (#73) | B-blk | Aksaka56 | #73, migrations, auth seam |
| | Repeat with unverified user, suspended account, ineligible profile, duplicate application; forbidden actions leave no application | C (D4: suspended/unverified/role on opportunities only; #73 for applications) | B-blk | Aksaka56, Najib | as above |
| | Owner reopens a closed opportunity with a future deadline; rejected after the deadline; archived opportunities cannot change (FR-73) | C (dev opportunity scenarios; D4 owner-only status changes) | B-blk | Aksaka56 | #68 |
| | Interest requests: repeated send returns the one pending request; only receiver accepts or declines; sender withdraws; parties notified | C (#74) | B-blk | Aksaka56 | #74, migrations, notification producers |
| | Owner-initiated interest path stays disabled until the verified-student recipient check (#109, open) exists | none | MISS (by decision) | Aksaka56 | #109 needs the user directory from auth |
| | Account deletion with the agreed confirmation policy | C and D (stack erasure tests, deletion router unmounted) | MISS: confirmation and retention policy open; planner, file worker and credit rule missing (D4 F3) | Najib, Amr, yusufkrkz | policy decisions |
| E02 | Post, answer, upvote, accept as separate users | C (#70, #71) | B-blk | Aksaka56 | migrations, auth seam |
| | Replay reward: one award per event, balanced transactions, no self-award | D (credit rehearsal) | B-blk | amrtaweel12 | credits composed with community events adapter |
| | Boost payout and refund; close boosted question without accepted answer; most-upvoted, earliest on tie, back to asker (FR-72) | D (credit rehearsal, partial); FR-59.3-59.5 proposed and O10 open | B-blk | amrtaweel12 | credits composed, O10 decision |
| | Report a post and resolve as Admin | B (moderation against #71 schema) | EV | Najib | #71 merged |
| | Another role cannot view the audit log | B (non-admin and suspended rejected) | EV | Najib | stack merge |
| E03 | Fail mail delivery; manual-verification request; Admin decides; audited; non-admin cannot; user restricted before approval | C, D (stack) | B-blk | Najib | stack, delivery migrations |
| E04 | Grounded CV summary | C (core on dev) | B-blk | yusufkrkz | routes mounted, real LLM |
| | Ranked search; shared allowance decreases | C (dev AI search fakes), D (allowance in #88) | B-blk | yalcinfu22 (#94), amrtaweel12 | #94, credits composed, Ollama |
| | CV Adaptor with exhausted allowance; confirmation; charge on success; release or refund on failure; only accepted edits in the downloaded CV | C (#124 core) | MISS (no routes or UI) | yusufkrkz | routes, UI, credits |
| | Disabled features use no allowance | B (feature switch and audit), D | EV | Najib, amrtaweel12 | credits composed |
| | Owner ranking uses the same grounded summary | C (#117 part 1) | B-blk | Ahmedsaid3 | part 2, #119 |
| E05 | Eligibility search, discovery, knowledge search with citations | C (#126, #111) | B-blk | yalcinfu22, yusufkrkz, Aksaka56 | #68, mounting, embedding service |
| | Chatbot in Turkish and English; links to source records; clarification; empty data | C (#93, #95) | B-blk | Ahmedsaid3 | chain #92, #93, #95 merged, LLM service |
| | Disable discovery; fault the LLM and the embedding provider independently | C (fakes) | B-blk | yusufkrkz, Ahmedsaid3 | real providers with fault injection |
| | Knowledge search: no match gives no answer; embedding unavailable or timed out gives linked `mode: "full_text"`; hidden posts and replies under hidden threads excluded; switch off gives full text and zero embedding calls | C (#111) | B-blk | Aksaka56 | #111 mounted on PostgreSQL |
| | Chatbot allowance: one conversation uses one run; failed answer releases its reservation; next success charges the conversation once | none located in merged code | B-blk | Ahmedsaid3, amrtaweel12 | chat composed with credits and allowance |
| E06 | Application update, answer, interest and deadline events reach the intended inbox | D (producer storage tests), partly C | B-blk; deadline scanning disabled by decision | Najib, Aksaka56 | producers wired to #73, #74, #70; audience policy for deadlines |
| | Read state; per-type preference | B | EV | Najib | stack merge |
| | Replay an event: no duplicate | D (producer and delivery storage) | EV | Najib | stack merge |
| E07 | Seed source, import twice, IDs, links, provenance; modify and remove; search reflects both | C (#63, own disposable database test) | B-blk | amrtaweel12 | slot, Alembic 001-007, `Database` wiring |
| | Failed source: three retries, no partial overwrite, another source succeeds | C (#63) | B-blk | amrtaweel12 | same |
| | Admin reads run and source details; anonymous, student, suspended denied | C (router has `require_admin`, unmounted) | B-blk | amrtaweel12 | auth seam, request-scoped DB |
| E08 | Frontend and backend health smoke over demo HTTPS | LOCAL (loopback HTTP only) | partial; HTTPS pending | amrtaweel12, Najib | demo deployment |
| | Single Alembic head; restore a recent backup into a disposable database; record backup age and restored revision | none on integrated code | B-blk | Najib, Amr | migrations 003-010, Docker with pgvector |
| | Daily backup records, uptime measurements, CI and branch protection | none | MISS (environment items) | team | demo deployment |
| E09 | Token lifetime, rotation and revocation, Argon2id | C (dev `tokens.py`, `passwords.py`), B (stack rotation, logout) | EV | Najib | stack merge |
| | Role boundaries | C (D4, mounted routes only: 45 tests) | partial | Najib | auth seam to make them real-service |
| | Security scan results | D3 dependency audits and ZAP (run 48840137719); frontend CSP finding open | EV | Najib | #129 |
| | Consent, deletion, prompt/log redaction, schema validation | C (D4: 3 pass, 7 strict xfail for #119) | B-blk (#119); deletion MISS | Ahmedsaid3, Najib | #119 fix |
| | No-fabrication checks; humans decide selection | C (AI search tests) | B-blk | yalcinfu22 | real provider run |
| | NFR-26 labelled evaluation, JSON retained | local run 8 Dec (`fb86920`, precision@5 0.967, Ollama); hosted run pending | EV | Furkan | provider settings |
| E10 | Measurements, section 3 | none | B-blk | team | deployment |
| | API fallback with injected timeouts | C | B-blk | team | real providers |
| | Main pages at 375 px and 1366 px, both languages | Browser check script on dev (`shell-browser-check.cjs`), component | B-blk | Najib | frontends #105-107 (drafts) |
| | Accessibility findings; SUS score | none | MISS (needs real users) | team | deployment |

## 3. Measurable criteria MC-01 to MC-15

Targets are as written in #99. MC-01–13 actuals are Pending; MC-14 is not measured for the approved local demo (see section 9); MC-15 remains contingent.

| ID | Exact target | Evidence available | Missing | Depends on |
|---|---|---|---|---|
| MC-01 | Access-token expiry at most 15 minutes, verified against configured lifetime | C: `ACCESS_TOKEN_LIFETIME = 15 min` on dev, token tests; B: refresh rotation | measurement on the integrated deployment (QA case E01-A04) | auth stack merge |
| MC-02 | Argon2id password hashing | C: `passwords.py` and tests on dev | configuration and stored-hash check on the deployment | auth stack |
| MC-03 | Non-AI API p95 at most 800 ms, 10 concurrent users, 5 min (login, profile, listing/filtering, application submit) | none | load script and report | integrated app, #68, #73, #114 |
| MC-04 | AI search p95 at most 20 s over at least 30 demo requests | none (Furkan's benchmark measures precision, not this) | 30 traced runs on demo hardware | #94, Ollama on the demo computer |
| MC-05 | Knowledge search p95 at most 5 s over at least 30 requests | none | traces | #111 mounted, embedding service |
| MC-06 | Chatbot complete answer p95 at most 20 s over at least 30 requests | none | traces | #95 chain, LLM service |
| MC-07 | Median mobile LCP at most 2.5 s per main page, three runs | none | Lighthouse exports | frontends #105-107, deployment |
| MC-08 | No horizontal overflow at 375 px and 1366 px on every main page | browser check script, component level | full browser run and screenshots | frontends, deployment |
| MC-09 | Lighthouse accessibility at least 90 per main page; keyboard and form labels pass | none | Lighthouse and manual checks | frontends |
| MC-10 | Mean SUS at least 68, at least five users | none | anonymised survey | users and deployment |
| MC-11 | 100% of main UI text in Turkish and English | C: language provider tests | resource audit and switch test | frontends |
| MC-12 | LLM and embedding calls fall back on error or at their 12 s and 4 s limits | C: fakes and timeout tests | fault-injection run against real providers | Ollama, #94, #111 |
| MC-13 | At most three retries after an initial background-job failure | C, D: outbox retry tests, import retry in #63 | run log from the integrated worker | stack, #63 |
| MC-14 | At least 99.5% healthy production checks every five minutes for seven days (2,016 checks, at most 10 failed), start and end timestamps recorded | none; LOCAL health smoke only | Not measured for approved local demo (see section 9) | production deployment only |
| MC-15 | **Contingent:** real-time chat delivers a message within 2 s, two browser sessions on the demo deployment, if scheduled | none | none unless scheduled | team decision; stays contingent |

**Historical scheduling risk, MC-14 (superseded by section 9).** The record needs seven full days. Counting back from 21 December 2026, the monitor must start no later than 14 December with zero margin for writing the report, and the integrated deployment, which does not yet exist, must already be running healthy at that point. This was recorded on 11 December; see section 9 for the current cutoff. If the deployment is not live in time, #99 allows the evidence to stay Pending and an environment decision approved by the team and TA to be recorded; the 99.5% target is not changed. Recommended: decide this week whether to start the monitor on the first stable deployment (even with fewer features) and record its exact window, rather than wait for the full feature set.

## 4. Najib's 35-case QA supplement (linked in #99)

The supplement (comment 7562876366) has A01-A11 (authentication and erasure), M01-M11 (administration, moderation, verification, AI controls, import status), N01-N08 (notifications) and S01-S05 (security evidence): 35 cases, all Pending by its own rule. They extend E01-E04, E06, E07 and E09; see the supplement for steps. Mapping to existing evidence, not repeated here:

| Group | Existing evidence | Remaining |
|---|---|---|
| A01-A07 (register, verify, login, tokens, logout, reset, route authorization) | B (login, refresh, logout, unauthorized) and D (stack auth storage) | registration, verification and reset on the integrated app; A07 route-by-route needs every router mounted (D4 covers the 9 protected routes on dev) |
| A08-A11 (deletion cases) | C, D (stack erasure tests) | MISS: router unmounted, policy open |
| M01-M06, M11 (admin users, moderation, audit, non-admin denial) | B (admin settings, audit, moderation, student denial) | M06 mail fault; M11 import-status API (#63 unmounted) |
| M07-M09 (AI settings, switches, usage) | B (settings, switch, audit) | provider counters with real AI features |
| M10 (import run status) | C (#63) | mounting |
| N01-N08 | B (inbox, read state, preferences), D (producers, delivery, outbox) | N01 real producers, N02 deadline scan (disabled by decision), N07 retries on a running worker, N08 deletion |
| S01-S03 | D3 audits and ZAP, D4 authorization, tokens and hashing | integrated route sweep |
| S04-S05 | D4 F1, F5 (#119 open) | consent recipients, trace review on the deployment |

## 5. Historical local limitations versus project blockers (superseded where noted in section 9)

| Local to this machine (Windows, no Docker, no PostgreSQL with pgvector) | Project integration blockers |
|---|---|
| Cannot run the baseline migration (`CREATE EXTENSION vector`), the restore smoke or any PostgreSQL test | #68 and #94 unmerged |
| `smoke_deployment.sh` needs `python3`; a wrapper was used | no authentication source on dev; stack unmerged |
| No Ollama here | migration slots 003-010 unallocated; teammate routes unmounted |
| | #119 open; credits not composed; deletion policy open |
| | no demo deployment, no HTTPS, frontends in draft |

**Existing GitHub Actions infrastructure that could run the remaining checks:** the two rehearsal workflows (`browser-acceptance-rehearsal.yml`, `credit-notification-rehearsal.yml`) start a `pgvector/pgvector:0.8.7-pg17` service container on a branch-specific push trigger; `ci.yml` runs the Docker test stages without a database. Once the code is on a branch, a rehearsal workflow of that shape can run, with disposable PostgreSQL and synthetic data: Alembic single-head and restore checks (`smoke_database_restore.sh`), E01 apply and interest-request steps, E02 boards and credits, E06 producers, E07 import, and the BDD scenarios in #82. It cannot supply a demo HTTPS endpoint, uptime, Lighthouse and SUS, real-hardware latency (MC-04-06) or the hosted-provider NFR-26 run. Nothing here changes a workflow.

## 6. Executed in this run

Disposable environment: dev `662e3b3` backend (`create_app()`, dependencies locked in `backend/uv.lock`, Python 3.13.17, Windows 11) on 127.0.0.1:8300 and the dev frontend build via `next start` on 127.0.0.1:3300. No database, credentials or data. Both processes were stopped afterwards by port.

| Check | Result |
|---|---|
| `smoke_deployment.sh` from #99 (unchanged) with backend and frontend URLs | PASS backend health, PASS frontend health, exit 0 |
| Same script with the backend URL as frontend (negative control) | exit 1, rejects the wrong service |
| `GET /opportunities/mine` on the real server | 401 `not_authenticated` |

This is the health step of E08 over loopback HTTP only; it is not a release pass.

## 7. Historical integration plan (updated delivery status in section 9)

1. Merge #68 and #94, then the authentication stack (seam, `Database` session, notifications, admin).
2. Team allocates migrations 003-010 in dependency order.
3. Mount in order: #73/#74, #70/#71, #114, #115/#127, #111, #126, #117 (after #119), #92/#93/#95, #63.
4. Add one rehearsal workflow for the integrated branch on the existing pgvector service pattern; run the E01, E02, E06, E07 steps and the Alembic head and restore check there.
5. Stand up the demo deployment with HTTPS and Ollama; start the MC-14 monitor immediately (latest 14 December), then run E01-E10, MC-03-13, and record results.

## 8. Historical requests for Amr (original draft)

1. Keep every "Latest release result" Pending; add a "Rehearsal evidence" column linking runs 48790260107 and 48794265931 (class B and D).
2. Credits: which adapters compose the module, who owns the migration slot, and the retention rule for the three credit foreign keys without `ON DELETE` (D4 F3a). Is O10 expected to close before E02 is run?
3. #63 import: migration slot and request-scoped database wiring for the admin router.
4. `smoke_deployment.sh` calls `python3`; add a `python` fallback or note it for Windows.
5. Demo deployment date, HTTPS endpoint, and who starts the seven-day monitor; if it cannot start by 14 December, the team and TA decision to record.
6. Which Gherkin criteria in the PR #122 v1.1 candidate each E-row should trace to (I mapped by FR range).

## 9. Delivery update — 13 December 2026

This section supersedes the dated status of the historical tables above, not the acceptance targets or their Pending results. GitHub dev is `6ec2afc1b4bbbeefefe4d896b3f29298b556b8ad`. #121 (dependency fix) merged at `a9f9a8d`; #94 (fixture reconciliation) merged at `6ec2afc`. The remaining source candidates are not assumed merged. #68 and the shared Database/migration chain still require owner delivery.

### Local integration checkpoints (contributor-reported execution)

| Checkpoint | Exact local revision | Evidence and limitations |
|---|---|---|
| B09-A | `98ced2c35cf7aa2234a354f8af6e9a53c2ff5020` | 864 PostgreSQL-backed suite tests reported passed, zero skips; numbered chain 010 rollback/re-upgrade/restore; caught-inner transaction behavior reproduced. |
| B09-B1 | `94c14a8223a4d00e987ea1d071b4aafb8166626a` | 1,991 distinct tests reported, including 358 PostgreSQL cases. Actual profile/reward HTTP and pool-capacity recovery, transactional settings read and rollback probes; draft schemas remain disposable. |
| B09-B2 | `862547e80e80ffe0b30a1c93e64ab75f2f682012` | 2,567 distinct backend tests (359 PostgreSQL cases included), 243 Vitest, 23 mounted Chromium checks plus bilingual smoke; 18 Git-dependent archive skips passed in Git-backed rerun. PostgreSQL 17.12/pgvector 0.8.7, one numbered head 010, upgrade/downgrade/re-upgrade and synthetic restore. Four dependency scopes clean; backend, Discovery and frontend production images built and returned HTTP 200 with networking disabled. |

These local checkpoints use reviewed pinned source compositions, not release branches. Counts overlap across checkpoints; do not sum them. Local evidence retained by Najib includes applied-revision manifests, commands, tree/file inventories, lockfiles, image digests and failed attempts/retries. This report has not independently executed those local suites.

B09-B1/B2 reported E01–E03 partial workflow evidence: reward boundaries, private balance/allowance reads, cancellation, rollback and pool recovery. A wholly hidden eligible pool released its reservation, consumed zero allowance and did not call the ranker. Deadline flag/cursor and inbox uncertain-write pagination defects were corrected locally. Lost-response recovery restored committed server state without replay. Hidden-opportunity SQL remains outside the numbered migration graph. Account deletion, paid boosts, continuous workers and real AI processing remain inactive. Owner decisions on O10, O12, vote-toggle rewards/paid settlement, verification delivery and notification destination routes remain open. The three credit-erasure FK blockers remain subject to approved retention/erasure policy.

### Published delivery evidence

| PR / exact published head | Local reported evidence | GitHub evidence |
|---|---|---|
| [#82](https://github.com/yalcinfu22/SynapseITU/pull/82) `d21044115a33b40e3b741b752afb8f1670c6c61b` | 553 backend incl. six PG cases and BDD; 66 frontend; bilingual Chromium smoke; audits and Docker builds | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130270527), [matching evaluation](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130270623) passed |
| [#123](https://github.com/yalcinfu22/SynapseITU/pull/123) `9c059b40b222288918a8ec1484d06e147f649b` | 11 scanner regressions, four clean audits, ZAP 0 high/5 medium/4 low/1 informational groups | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130268458), [security scans](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130268531) passed; open findings remain |
| [#105](https://github.com/yalcinfu22/SynapseITU/pull/105) `ea5bea00283b9cac8bc8a59f90ed675f1bd67219` | 128 Vitest, 9 mounted Chromium checks | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49142853097) passed |
| [#106](https://github.com/yalcinfu22/SynapseITU/pull/106) `16763f7e0e27c5beb244c21504b8ba7c9f176115` | 183 Vitest, 8 mounted Chromium checks | Stacked on #105; normal CI after integration/retarget |
| [#107](https://github.com/yalcinfu22/SynapseITU/pull/107) `a926284f3229617320c96369ce618403c13cc008` | 203 Vitest, 16 mounted Chromium checks | Stacked on #106; normal CI after integration/retarget |

All five published trees match their validated local candidates; the frontend mounted checks used a separate B09-B2 reference backend and disposable PG. These PRs remain open at this snapshot, and passing CI does not imply teammate approval. Backend source layers #131–135 and security/requirements candidates remain separately reviewed and unmounted as applicable. Retarget dependent PRs only after approved parent delivery; do not merge rehearsal branches.

### Release and measurement gates

Every E01–E10 and MC-01–13 actual remains Pending; MC-15 remains contingent. Per the TA-approved local setup (9 December, #43) and Ahmed's review clarification in #150, MC-14 will not be measured for this local demo; HTTPS is not applicable to the approved local setup. The historical production target remains unchanged and no uptime pass is claimed. Institutional mail, reviewed migrations, full producer wiring, privacy/retention and real-provider acceptance remain unresolved. #139 and #140 are open customer requests, not silently approved requirements.

Najib Attar reports hands-on implementation, analysis, manual validation and review throughout the local work. Automated execution and AI-assisted integration are distinct from human tests; exact human review minutes and token counts are unavailable. No new test execution is claimed by this documentation refresh.
