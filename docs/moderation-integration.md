# Moderation integration review

FR-11, FR-12 and FR-16 cover the queue, resolution, audit and Admin access. FR-51
owns post report creation. The report-to-resolution flow is UC-13 and SC-13
(US-08 and US-42). UC-23 covers the corresponding read-only audit review
(US-09). See the [Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec.md).

| Source | Contract used |
|---|---|
| [PR #70](https://github.com/yalcinfu22/SynapseITU/pull/70), `44af5a6afd249f7382fca4068108f46227577294` | Revision 003 owns boards and posts. It defines visible, hidden and removed states, author detachment and same-board parent links. Board readers filter on visible posts. |
| [PR #71](https://github.com/yalcinfu22/SynapseITU/pull/71), `907afdb4a03cb139af1c045097157aa65e877352` | Revision 004 owns reports, status, reason, target and resolution time. Open reports require exactly one target. Verified post reporting and duplicate-open-report rejection belong to the board producer. |
| [ADR-0003](adr/0003-database-access.md), [ADR-0004](adr/0004-api-conventions.md) | Use the async SQLAlchemy session, parameterized SQL, Admin guard, an `items` envelope and sanitized errors. |
| [PR #86](https://github.com/yalcinfu22/SynapseITU/pull/86) and local delivery persistence | Hide and warn enqueue `moderation.outcome` with the report ID, outcome and authoritative recipient ID. Existing delivery applies preferences, recipient checks and terminal deduplication. |

The reviewer can filter by status and post or user target. The cursor is the
last row's creation timestamp and ID. Report details project the reason, target,
thread title, reported body, visibility and the subject's latest 20 moderation
audit actions. The queue omits reporter identities. History follows live report
links, so a detached user generates no account history lookup.

Resolution checks the acting administrator again under the membership lock
`(411, 22)` and user row lock. It then locks the report, the reported post if
present and the subject. The latest access JTI and session are checked before
writing. Suspension revokes credentials in the same transaction. Post changes,
report closure, the append-only audit event and any notification intent commit
together. Dismissal leaves visibility as found. Removal sets `visibility='removed'`
and retains the reported post and audit links. There is no purge or retention
policy in this unit. Hidden and removed posts remain subject to the board's visibility rules.

## Activation and remaining work

The default app does not mount the review endpoints. Under the existing isolated
HTTPS integration profile only, `SYNAPSEITU_REVIEW_MODERATION=1` adds the routes
after fixture identity and table readiness are verified. The matching Next.js
review flag exposes the navigation entry and page. Browser operations reuse the
existing bearer transport and do not replay writes. Report producer routes,
migration ordering, a full report-to-inbox acceptance run and production
approval remain dependencies. No teammate migration is copied or changed.

Confirm with the board owner whether post reports may be filed again after
resolution. The current partial unique index covers open reports, while FR-51
describes a message for a user who already reported the post. The producer only
exposes post reporting. Moderation understands user-target reports already
supported by the schema. User report creation has no new route here. Account
erasure still needs a policy for open report targets and retained reason text.
The restrictive audit foreign key and immutable audit safeguards remain intact.

## PostgreSQL handoff

Use an authorized, dedicated loopback PostgreSQL instance with pgvector and the
same local role and port conventions as the delivery tests. The shared fixture
creates and drops a distinct database per case. Keep both opt-ins disabled on
shared instances. The #71 head must exist as a local Git object. The tests read
the exact 002–004 SQL from that object and apply it inside the disposable
fixture, alongside the existing auth, delivery and audit drafts.

From `backend/`, set `SYNAPSEITU_TEST_POSTGRES=1` and
`SYNAPSEITU_TEST_MODERATION_POSTGRES=1`, then run:

```text
uv run --locked python -m pytest -q -rs ../tests/backend/integration/test_moderation_storage.py
```

## WBS-16.5 AI usage

- Model. OpenAI Codex (GPT-6 family). The contributor reported an independent ChatGPT replay of the earlier FR-09 patch.
- AI assistance. Verified and preserved FR-09, implemented the scoped browser corrections and moderation integration, wrote tests and documentation, and ran the local checks.
- Contributor work. The contributor supplied the acceptance scope and reviewed tree, set the production and database boundaries, and reported that #76 coordination had already been posted. Manual implementation or contributor-run tests were not recorded for this unit.
- Corrections during validation. The first frontend run queried the wrong accessible label for the shared confirmation button. Updated the queries and supplied moderation-specific confirmation text. Corrected imports and moved Git reads to a synchronous setup fixture in the PostgreSQL test suite.
- Human effort and model token counts. Human effort was not recorded. Exact AI token counts were unavailable.
