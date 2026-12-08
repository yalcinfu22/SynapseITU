# SynapseITU v1.0 test specification and report

WBS-15.2 and WBS-16.4. Target submission 21 December 2026.
The requirement IDs follow the [Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/main/docs/RequirementsSpec.md) and include FR-70–73 from [Requirements Analysis v1.0](https://github.com/yalcinfu22/SynapseITU/blob/6873279/docs/RequirementsAnalysis.md).
The release run uses synthetic accounts, CVs, institutions and posts on staging.

## Release scenarios and traceability

| Case | Requirement | Steps and expected result | Latest staging result |
|---|---|---|---|
| E01 · Register to apply | FR-01–09, FR-17–19, FR-25–27, FR-30–33, FR-35–37, FR-70, FR-71, FR-73 | Register a student, verify their institutional email, capture CV consent, create an eligible profile, find an open opportunity and apply. The owner sees the application and can accept it. Repeat with an unverified user, a suspended account, an ineligible profile and a duplicate application. Verify forbidden actions leave no new application. Reject a duplicate email and a password shorter than 10 characters (FR-70). Verify consented PDF CVs up to 10 MB are private and that replacing or deleting a CV also removes its old file and summary (FR-71). Verify the Owner can reopen a closed opportunity with a future deadline. Reject reopening after the deadline and changes to archived opportunities (FR-73). Exercise interest requests and account deletion. | Pending |
| E02 · Moderation and credits | FR-10, FR-13, FR-16, FR-46–51, FR-56–59, FR-72 | Post and answer a question as separate users, upvote and accept the answer, then replay the reward event. Verify one credit award per event, balanced transactions, boost payout and refund paths, and no self-award. Close a boosted question without accepting an answer. Verify the boost goes to the most-upvoted eligible answer, to the earliest eligible answer when votes tie, and back to the asker when there is no other answer (FR-72). Report a post, resolve it as Admin, and confirm another role cannot view the audit log. | Pending |
| E03 · Manual verification | FR-02–04, FR-11–13 | Cause mail delivery to fail for a synthetic registration. Check the manual-verification request, allow an active Admin to decide, and verify the decision is audited. Verify non-admin users cannot decide and the user remains restricted before approval. | Pending |
| E04 · CV and shared AI allowance | FR-14–15, FR-21–24, FR-38–39, FR-42–43, FR-59–60 | Generate a grounded CV summary, complete a ranked search, and observe the shared allowance decrease. Attempt the CV Adaptor with an exhausted allowance. Check the confirmation, charge on success, release or refund on failure, and confirm disabled features use no allowance. Verify only accepted edits appear in the downloaded CV. Review owner ranking using the same grounded summary. | Pending |
| E05 · Search, discovery and chatbot | FR-35–43, FR-52–54 | Exercise eligibility search, discovery and knowledge search with citations. Ask the chatbot in Turkish and English, require links to source records, and test clarification and empty data. Disable discovery and fault the LLM and embedding provider independently. Verify the documented fallback and that a service failure is distinguishable from an empty result. | Pending |
| E06 · Notifications | FR-61–63 | Trigger an application update, answer, interest request and deadline event. Check the intended recipient's inbox, read state, and per-type preference. Replay an event and confirm the inbox does not gain a duplicate. | Pending |
| E07 · University import and admin status | FR-65–69, NFR-18–19 | Seed the dummy source, import twice, and verify IDs, links and provenance. Modify and remove records and verify search reflects both changes. Fail one source on the next run, verify three retries and no partial overwrite, and confirm another source can succeed. Read run and source details as Admin, and verify anonymous, student and suspended users are denied. | Pending |
| E08 · Deployment and recovery | NFR-04, NFR-20–21, NFR-27 | Run the frontend and backend health smoke over staging HTTPS. Verify a single Alembic head and restore a recent backup into a disposable database. Record the backup age and restored revision. Check daily backup records, production uptime measurements and CI/branch protection separately. | Pending |
| E09 · Security, privacy and AI quality | NFR-01–03, NFR-05–07, NFR-22–26 | Check token lifetime, rotation/revocation, password hashing and role boundaries. Record security scan results. Check consent, deletion, prompt/log redaction, output schema validation, no-fabrication checks, and that humans make selection decisions. Run the NFR-26 labelled evaluation and retain its JSON. | Pending |
| E10 · Performance, usability and localization | NFR-08–17 | Run the measurements below. Check API fallback behavior with injected timeouts, and inspect all main pages at 375 px and 1366 px in both languages. Record accessibility findings and the survey score. | Pending |

FR-20, FR-28–29, FR-34, FR-44–45, FR-55, FR-64 and NFR-28 are contingent.
Run their associated Requirements Specification scenarios if the team schedules those features.

## Measurable criteria

| ID | Measurement and target | Actual | Evidence |
|---|---|---|---|
| MC-01 | Access-token expiry ≤ 15 min; verify against configured lifetime | Pending | Token tests |
| MC-02 | Password hashing uses Argon2id | Pending | Auth configuration and test |
| MC-03 | Non-AI API p95 ≤ 800 ms, 10 concurrent users for 5 min | Pending | Load report for login, profile, listing/filtering and application submission |
| MC-04 | AI search p95 ≤ 20 s over at least 30 staging requests | Pending | Staging traces |
| MC-05 | Knowledge search p95 ≤ 5 s over at least 30 staging requests | Pending | Staging traces |
| MC-06 | Chatbot complete-answer p95 ≤ 20 s over at least 30 staging requests | Pending | Staging traces |
| MC-07 | Median mobile LCP ≤ 2.5 s per main page, three runs | Pending | Lighthouse exports |
| MC-08 | No horizontal overflow at 375 px and 1366 px on every main page | Pending | Browser run and screenshots |
| MC-09 | Lighthouse accessibility ≥ 90/100 per main page; keyboard and form labels pass | Pending | Lighthouse and manual checks |
| MC-10 | Mean System Usability Scale ≥ 68, at least five users | Pending | Anonymized SUS results |
| MC-11 | 100% of main UI text available in Turkish and English | Pending | Resource audit and language-switch test |
| MC-12 | LLM and embedding calls fall back on error or at their 12 s and 4 s timeout limits | Pending | Fault-injection run |
| MC-13 | At most three retries after an initial background-job failure | Pending | Run log |
| MC-14 | ≥ 99.5% healthy production checks every five minutes for seven days | Pending | Monitor export with a recorded start and end timestamp |
| MC-15 | Contingent real-time chat delivers a message within 2 s | Contingent | Two browser sessions on staging if scheduled |

## Run commands and evidence

From the repository root, run the backend and frontend CI test stages and run the
staging health smoke with the deployed service URLs.

```bash
docker build -f backend/Dockerfile --target test .
docker build -f frontend/Dockerfile --target test .
bash tests/backend/integration/smoke_deployment.sh "$BACKEND_URL" "$FRONTEND_URL"
```

Use the branch-specific commands in the importer, credits, migration and
evaluation documentation for E04 and E07–E09. For each staging run, record
commit, environment, date, test IDs, result and a log or artifact link.
Local tests with injected authentication or provider fakes are component evidence.
Mark a staging scenario passed after its complete workflow runs on staging.

### Local evidence for E09 · NFR-26

Furkan ran the labelled benchmark three times on 8 December 2026 at `fb86920`
using local Ollama with `qwen3.5:9b` and `qwen3-embedding:0.6b`. All 10 queries
used LLM ranking each time. Precision@5 was 0.967 for AI search, 0.933 for
the embedding baseline and 0.467 for the keyword baseline in all three runs.
This passes the local ranking criterion. Hosted-provider verification and
staging latency measurements remain pending. [Run evidence](https://github.com/yalcinfu22/SynapseITU/issues/51#issuecomment-7498012317)
