# Test plan

WBS-15.1 sets up shared runners and fixtures. WBS-15.2 tracks critical flows through staging. Requirement and scenario IDs refer to the [Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/main/docs/RequirementsSpec.md) and [Appendix A](https://github.com/yalcinfu22/SynapseITU/blob/main/docs/RequirementsSpec_Appendix_A.md).

## Test levels and environments

| Level | Responsibilities | Where to run |
| --- | --- | --- |
| Unit | Module owners check rules, edge cases and safe errors. | Local pytest and Vitest, plus the backend and frontend Docker test stages in CI. |
| Integration | Module owners check data contracts, transaction behaviour and service boundaries with test services. | Local Compose with a disposable test database. Opt in to PostgreSQL tests with `SYNAPSEITU_TEST_POSTGRES=1`. |
| Acceptance | Module owners turn Appendix A scenarios into executable checks. QA reviews requirement coverage. | pytest-bdd runs with the existing backend pytest suite locally and in CI. |
| Browser | QA and module owners smoke-test the Next.js app and cover critical flows as modules become available. | Playwright Chromium against local Next.js in CI. Run the complete WBS-15.2 flows on staging. |

## Fixture and test conventions

- Put Gherkin stories in `tests/backend/acceptance/features/` and bind them in a nearby `test_*.py` module. Use `conftest.py` for shared fixtures scoped to the relevant test directory.
- Use small synthetic datasets, deterministic clocks and a clean fixture per test. Identify which boundary is in memory when recording evidence. Use isolated PostgreSQL and test mail for flows that need persistence or verification.
- Put browser tests in `tests/frontend/e2e/` as `*.spec.ts`. Prefer accessible roles and visible text. Reuse Playwright's test context and `page` fixture. Keep Vitest tests as `*.test.ts(x)`.
- Use test accounts and test payloads. Keep credentials and personal data out of test artifacts. Reset test-owned state between scenarios.

## Coverage and evidence

| Scenario | Requirement / story | Expected result | Actual result and evidence | Status |
| --- | --- | --- | --- | --- |
| Eligibility search, service acceptance | FR-35, FR-36, US-32 | The institution filter and eligible-only setting return only the qualifying result. | Passed locally with `uv run --locked python -m pytest -c pyproject.toml ../tests/backend/acceptance`. CI run link pending. | Implemented, CI evidence pending |
| Public landing page, browser smoke | WBS-14.2, WBS-15.1 | Chromium displays the SynapseITU heading and introduction. | Passed locally with `npm run test:e2e` using headless Chromium. CI run link pending. | Implemented, CI evidence pending |
| Register to apply | FR-01–04, FR-30, US-01, US-04, US-21 | Register, verify and submit an eligible application. Confirm its status is "submitted" and the opportunity owner is notified. Reject unverified and ineligible applicants. | — | Planned |
| Ask, answer and earn credit | FR-56, US-39, US-41, US-51 | Post a question and accept an answer. Award the configured accepted-answer reward (5 credits by default) and record exactly one corresponding ledger entry. | — | Planned |
| Report and moderate a post | FR-11, US-42 | Queue a report with its reason, resolve it as Admin and record the decision. Reject non-Admin moderation. | — | Planned |
| Admin manual verification | FR-04, N-08, SC-FR-04 | After delivery failure, allow an Admin decision and record the audit event. Reject an unauthorized request. | — | Planned |
| Admin university import status | FR-69, SC-FR-69 | Show the failed source and last successful run to an Admin without changing good records. Deny non-Admin access. | — | Planned |

For each run, record the date, commit SHA, environment, suite and scenario, expected and actual results, and a link to CI or local evidence. Mark skipped or blocked cases with a reason. Link failures to a GitHub issue with a reproducible case, severity, affected requirement and owner. Record the fix and successful rerun before accepting a scenario. WBS-15.1 requires both new runners to execute in CI. WBS-15.2 acceptance requires the critical flows to pass on staging.
