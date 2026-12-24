# SynapseITU v1.0 test specification and report

WBS-15.2 and WBS-16.4. Target submission 21 December 2026.
The requirement IDs follow the [Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/main/docs/RequirementsSpec.md) and include FR-70–73 from [Requirements Analysis v1.0](https://github.com/yalcinfu22/SynapseITU/blob/6873279/docs/RequirementsAnalysis.md).
The release run uses synthetic accounts, CVs, institutions and posts on the
demo computer under the approved [local deployment decision](https://github.com/yalcinfu22/SynapseITU/issues/43).
E08 and MC-03–06 run on that deployment. For MC-14, collect the seven-day
monitor record if the demo deployment is available for that period. Keep
incomplete evidence pending and record any environment decision approved by
the team and TA. The targets below still apply.

## Release scenarios and traceability

| Case | Requirement | Steps and expected result | Latest release result |
|---|---|---|---|
| E01 · Register to apply | FR-01–09, FR-17–19, FR-25–27, FR-30–33, FR-35–37, FR-70, FR-71, FR-73 | Register a student, verify their institutional email, capture CV consent, create an eligible profile, find an open opportunity and apply. The owner sees the application and can accept it. Repeat with an unverified user, a suspended account, an ineligible profile and a duplicate application. Verify forbidden actions leave no new application. Reject a duplicate email and a password shorter than 10 characters (FR-70). Verify consented PDF CVs up to 10 MB are private and that replacing or deleting a CV also removes its old file and summary (FR-71). Verify the Owner can reopen a closed opportunity with a future deadline. Reject reopening after the deadline and changes to archived opportunities (FR-73). For interest requests, verify a repeated send returns the one pending request for the opportunity and pair, only the receiver can accept or decline, the sender can withdraw, and the parties receive the required notifications. Keep the owner-initiated path disabled until the verified-student recipient check in #109 is available. Exercise account deletion with the agreed confirmation policy. | Pending |
| E02 · Moderation and credits | FR-10–13, FR-16, FR-46–51, FR-56–59, FR-72 | Post and answer a question as separate users, upvote and accept the answer, then replay the reward event. Verify one credit award per event, balanced transactions, boost payout and refund paths, and no self-award. Close a boosted question without accepting an answer. Verify the boost goes to the most-upvoted eligible answer, to the earliest eligible answer when votes tie, and back to the asker when there is no other answer (FR-72). Report a post and check the Admin queue and report context. Exercise hide/remove, warn/suspend and dismissal on separate fixtures. Verify each permitted action changes the intended content or account, persists its audit event, and generates the applicable notification. Confirm disallowed moderation actions have no side effects and another role cannot view the audit log. | Pending |
| E03 · Manual verification | FR-02–04, FR-12–13 | Cause mail delivery to fail for a synthetic registration. Check the manual-verification request, allow an active Admin to decide, and verify the decision is audited. Verify non-admin users cannot decide and the user remains restricted before approval. | Pending |
| E04 · CV and shared AI allowance | FR-14–15, FR-21–24, FR-38–39, FR-42–43, FR-59–60 | Generate a grounded CV summary, complete a ranked search, and observe the shared allowance decrease. Attempt the CV Adaptor with an exhausted allowance. Check the confirmation, charge on success, release or refund on failure, and confirm disabled features use no allowance. Verify only accepted edits appear in the downloaded CV. Review owner ranking using the same grounded summary. | Pending |
| E05 · Search, discovery and chatbot | FR-35–43, FR-52–54, FR-59 | Exercise eligibility search, discovery and knowledge search with citations. Ask the chatbot in Turkish and English, require links to source records, and test clarification and empty data. Disable discovery and fault the LLM and embedding provider independently. For knowledge search, verify that no match reports no answer, an unavailable or timed-out embedding provider returns linked full-text results (`mode: "full_text"`), and hidden posts and replies under hidden threads are excluded. With the knowledge-search switch off, verify full-text results and zero embedding calls. For chatbot allowance, verify that one conversation uses one run, a failed answer releases its reservation, and the next successful answer charges the conversation once. | Pending |
| E06 · Notifications | FR-61–63 | Trigger an application update, answer, interest request and deadline event. Check the intended recipient's inbox, read state, and per-type preference. Replay an event and confirm the inbox does not gain a duplicate. | Pending |
| E07 · University import and admin status | FR-65–69, NFR-18–19 | Seed the dummy source, import twice, and verify IDs, links and provenance. Modify and remove records and verify search reflects both changes. Fail one source on the next run, verify three retries and no partial overwrite, and confirm another source can succeed. Read run and source details as Admin, and verify anonymous, student and suspended users are denied. | Pending |
| E08 · Deployment and recovery | NFR-04, NFR-20–21, NFR-27 | Run the frontend and backend health smoke over demo HTTPS. Verify a single Alembic head and restore a recent backup into a disposable database. Record the backup age and restored revision. Check daily backup records, production uptime measurements and CI/branch protection separately. | Pending |
| E09 · Security, privacy and AI quality | NFR-01–03, NFR-05–07, NFR-22–26 | Check token lifetime, rotation/revocation, password hashing and role boundaries. Record security scan results. Check consent, deletion, prompt/log redaction, output schema validation, no-fabrication checks, and that humans make selection decisions. Run the NFR-26 labelled evaluation and retain its JSON. | Pending |
| E10 · Performance, usability and localization | NFR-08–17 | Run the measurements below. Check API fallback behavior with injected timeouts, and inspect all main pages at 375 px and 1366 px in both languages. Record accessibility findings and the survey score. | Pending |

FR-20, FR-28–29, FR-34, FR-44–45, FR-55, FR-64 and NFR-28 are contingent.
Run their associated Requirements Specification scenarios if the team schedules those features.

## Supplemental acceptance cases

Najib’s [35-case QA supplement](https://github.com/yalcinfu22/SynapseITU/pull/99#issuecomment-7562876366)
extends E01–E04, E06–E07 and E09. Use its detailed authentication and erasure cases,
admin and audit cases, settings and feature-disable cases, notification delivery
and persistence cases, and dependency-audit/ZAP evidence criteria. Treat each
proposed case as pending until executed against the integrated release candidate.
Confirmation and retention decisions identified in the supplement remain open.
For E05, retain the existing conversation-count and failed-attempt release
checks. After O10 is agreed and requirements v1.1 is approved, extend the
coverage to the exhausted-allowance and later-turn boundary cases under the
proposed FR-59.3–59.5. These additions remain pending.

## Measurable criteria

| ID | Measurement and target | Actual | Evidence |
|---|---|---|---|
| MC-01 | Access-token expiry ≤ 15 min; verify against configured lifetime | Pending | Token tests |
| MC-02 | Password hashing uses Argon2id | Pending | Auth configuration and test |
| MC-03 | Non-AI API p95 ≤ 800 ms, 10 concurrent users for 5 min | Pending | Load report for login, profile, listing/filtering and application submission |
| MC-04 | AI search p95 ≤ 20 s over at least 30 demo requests | Pending | Demo traces |
| MC-05 | Knowledge search p95 ≤ 5 s over at least 30 demo requests | Pending | Demo traces |
| MC-06 | Chatbot complete-answer p95 ≤ 20 s over at least 30 demo requests | Pending | Demo traces |
| MC-07 | Median mobile LCP ≤ 2.5 s per main page, three runs | Pending | Lighthouse exports |
| MC-08 | No horizontal overflow at 375 px and 1366 px on every main page | Pending | Browser run and screenshots |
| MC-09 | Lighthouse accessibility ≥ 90/100 per main page; keyboard and form labels pass | Pending | Lighthouse and manual checks |
| MC-10 | Mean System Usability Scale ≥ 68, at least five users | Pending | Anonymized SUS results |
| MC-11 | 100% of main UI text available in Turkish and English | Pending | Resource audit and language-switch test |
| MC-12 | LLM and embedding calls fall back on error or at their 12 s and 4 s timeout limits | Pending | Fault-injection run |
| MC-13 | At most three retries after an initial background-job failure | Pending | Run log |
| MC-14 | ≥ 99.5% healthy production checks every five minutes for seven days | Pending | Monitor export with a recorded start and end timestamp |
| MC-15 | Contingent real-time chat delivers a message within 2 s | Contingent | Two browser sessions on the demo deployment if scheduled |

## Run commands and evidence

From the repository root, run the backend and frontend CI test stages and run the
demo health smoke with the deployed service URLs.

```bash
docker build -f backend/Dockerfile --target test .
docker build -f frontend/Dockerfile --target test .
bash tests/backend/integration/smoke_deployment.sh "$BACKEND_URL" "$FRONTEND_URL"
```

Use the branch-specific commands in the importer, credits, migration and
evaluation documentation for E04 and E07–E09. For each release run, record
commit, environment, date, test IDs, result and a log or artifact link. For
AI measurements, record the machine and hardware, provider and model, configured
timeouts, and measurement window. If the CPU demo misses a latency or fallback
target, record the measured value and the applicable O11 decision rather than
changing the target.
Local tests with injected authentication or provider fakes are component evidence.
Mark a release scenario passed after its complete workflow runs on the integrated deployment.

### Local evidence for E09 · NFR-26

Furkan ran the labelled benchmark three times on 8 December 2026 at `fb86920`
using local Ollama with `qwen3.5:9b` and `qwen3-embedding:0.6b`. All 10 queries
used LLM ranking each time. Precision@5 was 0.967 for AI search, 0.933 for
the embedding baseline and 0.467 for the keyword baseline in all three runs.
This passes the local ranking criterion. Hosted-provider verification and
integrated latency measurements remain pending. [Run evidence](https://github.com/yalcinfu22/SynapseITU/issues/51#issuecomment-7498012317)

### Component tests for E01, E04, E05, E09 and E10 · eligibility, AI search and chatbot tools

WBS-7.1, WBS-8.2 and the tools part of WBS-10.3. A local run on 12 December 2026 at `b5653e4` passed
all tests in these files. The stores, the LLM and the
embedding provider are fakes, so each row is component evidence. The release
result of each case stays pending.

| Case | Requirement | Test file | Tests |
|---|---|---|---|
| E01, E05 | FR-35–37 (US-32, US-33, SC-FR-37) | `tests/backend/acceptance/test_eligibility_scenarios.py` | 6 |
| E01, E05 | FR-36: one rule test for each requirement type of the WBS-14.7 schema | `tests/backend/unit/test_eligibility_rules.py`, `test_eligibility_verdict.py` | 25, 6 |
| E01, E05 | FR-35, FR-36, NFR-19: route, roles and error body | `tests/backend/unit/test_eligibility_api.py`, `test_eligibility_accepts_applications.py` | 14, 2 |
| E04, E05 | FR-38, FR-39 (US-34, US-37, UC-07 E2) | `tests/backend/acceptance/test_ai_search_scenarios.py` | 4 |
| E05, E10 | FR-38, FR-39, NFR-17, NFR-22: shortlist of 20, batches, schema check and the two fallbacks | `tests/backend/unit/test_ai_search_ranking.py` | 21 |
| E04 | FR-15, FR-38, FR-59: outcomes; reserve, then settle or release the allowance | `tests/backend/unit/test_ai_search_service.py` | 13 |
| E04, E05 | FR-38, NFR-19: route, verified student and error body | `tests/backend/unit/test_ai_search_api.py` | 15 |
| E09 | NFR-07: e-mail addresses and phone numbers removed from the prompt and the embedding input | `tests/backend/unit/test_redaction.py` and cases in `test_ai_search_ranking.py` | 1 |
| E05 | FR-35, FR-39: shared terms for the search and the full-text fallback | `tests/backend/unit/test_text_shared_terms.py` | 1 |
| E05 | FR-53, FR-54, NFR-24: chatbot tools | `tests/backend/unit/test_chatbot_tools.py` | 21 |
| E05 | FR-53, FR-54: the chat flow with the real chatbot tools | `tests/backend/unit/test_chatbot_with_real_tools.py` | 7 |
| E09 | NFR-26: harness and pass rule | `tests/backend/unit/test_evaluation.py`, `test_evaluation_ai_search.py` | 8, 7 |
| E05 | FR-35, FR-36, FR-38, FR-39, NFR-16, NFR-19: search page and "Most fitting for me" page | `tests/frontend/search-page.test.tsx`, `most-fitting-page.test.tsx` | 34 |

### Limits of the local evidence · WBS-7.1, WBS-8.2 and chatbot tools

- **NFR-26.** The NFR-26 run of 8 December 2026 (#51) used one labelled set (`labelled_set_v1.json`,
  10 queries and 24 documents), the 9B model where the default setting has
  the 4B model, and timeouts longer than the 12 s and 4 s of NFR-17. The
  three later sets (30 more queries) were not run. The model and the sets of
  the final measurement are not decided.
- **NFR-17 and MC-12 for AI search.** The two fallbacks are tested with
  injected timeouts and provider errors at the component level. The limits
  of 12 s and 4 s are the code defaults. `backend/.env.example` has 90 s and
  30 s for a slow local model. A run with those values is not evidence for
  MC-12.
- **NFR-23.** It names the CV summary, the CV Adaptor and the candidate
  ranking. The reasons of the AI search are checked by the output schema
  (NFR-22) only.
- **Connected in `dev`.** `GET /eligibility/opportunities` reads PostgreSQL
  (#194), so E04 and E05 are no longer blocked by wiring for this route.
  `POST /ai-search/runs` is built in the running application (#185). Its
  stored switch is off by default. Since #200 an administrator can set it
  (`PATCH /admin/settings/ai_feature.ai_search`), and
  `python -m app.admin.grant` makes a verified account an administrator
  (#196). MC-03 and MC-04 have no measured value yet.
- **Chatbot tools.** The tool tests call the tools directly.
  `tests/backend/unit/test_chatbot_with_real_tools.py` (#161) runs the chat
  flow with the real tools and a scripted model. No test uses a real model.

## Module-level acceptance and verification — 20 December 2026

Owner: Ahmet Yusuf Kurukız (WBS-3.1, 4.1, 4.2, 8.3; WBS-15.5 UI checks).

The following cases supplement E01, E04, E05, E09 and E10. Verification evidence
is attributed to the tested revisions. All integrated release results remain
Pending until the complete workflows pass on the agreed demo deployment.

| Case | Requirements | Acceptance checks |
|---|---|---|
| E01 — Profile | FR-17–19, FR-71 | Persist five profile sections; preserve invalid input; award the configured profile reward (initially 10 credits) exactly once; verify consent, private PDF storage, replacement, deletion and role isolation. |
| E04 — CV Summary | FR-21, NFR-22–23 | Verify schema validation, source grounding, timeout and retry behavior, ten synthetic CVs, student display and stale-result invalidation. |
| E04 — CV Adaptor | FR-22–24, FR-60 | Assess all opportunity requirements, reject fabricated suggestions, persist decisions, export accepted edits only and verify allowance and credit settlement. Evaluate ten synthetic CV–opportunity pairs. |
| E05 — Discovery | FR-40–42, NFR-17, NFR-27 | Verify independent service routing, published opportunity visibility, source links, interest matching, full-text fallback after the specified 4-second embedding timeout, and feature-switch isolation. |
| E09 — Privacy | FR-09, NFR-06–07 | Verify approved recipients, minimized inputs, authorization, private storage, stale dispatch protection and coordinated account deletion. |
| E10 — UI quality | MC-07–11 | Measure LCP, both viewport widths, accessibility, keyboard navigation, SUS and TR/EN language completeness under the existing measurement conditions above. |

### Existing verification evidence

- **Profile ([#113](https://github.com/yalcinfu22/SynapseITU/issues/113)):**
  [25 authenticated browser/PostgreSQL checkpoints](https://github.com/yalcinfu22/SynapseITU/issues/113#issuecomment-7866269134)
  passed at `b1a80574`, including private PDF lifecycle and repeated-save reward
  protection. Full account erasure and concurrent reward acceptance remain pending.
- **CV Summary ([#64](https://github.com/yalcinfu22/SynapseITU/issues/64),
  [#205](https://github.com/yalcinfu22/SynapseITU/pull/205)):** 286 focused
  PostgreSQL tests passed in contributor verification at `f92c374`.
  Furkan reported 3,081 backend passes (7 Windows-only skips) and 428 frontend
  passes on synchronized head `93a4fb2`, plus a successful local synthetic CV
  and Most Fitting workflow. Historical ten-sample [core evaluation](../evaluation/cv-summary/README.md)
  run 4 returned 10 ready summaries, 9 exact matches and zero unexpected
  items, but predates the integrated runtime evidence filter. Final integrated
  evaluation and [#225](https://github.com/yalcinfu22/SynapseITU/pull/225) remain pending.
- **CV Adaptor ([#124](https://github.com/yalcinfu22/SynapseITU/pull/124),
  [#189](https://github.com/yalcinfu22/SynapseITU/pull/189)):** The historical
  [ten-pair evaluation](../cv-adaptor-core.md) returned 24/24 correct assessments
  on successful V1 responses, but only 12/20 adaptations completed (8 timeouts).
  Contributor trial-merge PostgreSQL regression on 20 December (merging
  `b3fe3ac` with `f9963dd` and the scoped migration-test correction) passed
  79 tests, with one existing Alembic configuration warning. This count is
  from the contributor's local PowerShell log, not a published CI artifact.
  Full browser acceptance did not complete because the rehearsal timed out
  at login. [#189 CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/50628601419)
  passed at `3b0b2a8`; this does not replace integrated acceptance.
- **Discovery ([#126](https://github.com/yalcinfu22/SynapseITU/pull/126),
  [#209](https://github.com/yalcinfu22/SynapseITU/pull/209)):** 600 focused
  backend tests passed on the earlier runtime candidate `192f6a4`.
  Both standalone ASGI and real loopback process regressions passed at
  `0afbcfe`. [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/50634264680)
  passed at `edd5620`. Integrated browser, deployment (O12) and account-erasure
  acceptance remain pending.
- **UI quality ([#216](https://github.com/yalcinfu22/SynapseITU/pull/216)):**
  Historical Lighthouse 13.8.0 audits reported accessibility scores of 100/100
  and no horizontal overflow across 58 distinct snapshots at the recorded
  revisions. The paired viewport/locale coverage was EN at 1366 px and TR at
  375 px, not the complete matrix. Some retest snapshots used development
  authentication or unsettled pages. The complete release matrix, manual
  keyboard and form-label checks, LCP, SUS and language completeness remain
  pending.

All AI-related acceptance uses synthetic data until the approved consent,
recipient and privacy conditions are verified. These results do not establish
final release acceptance. No new test execution is claimed by this evidence
update; the earlier contributor and teammate verification is attributed above.
