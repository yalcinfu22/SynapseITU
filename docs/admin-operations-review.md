# Administration operations review

The local review starts at `2d2a7c633304f9287d0416ea930229fb401b0756`.
The default application, FR-09 capability and moderation gates keep their
existing activation behavior.

| Scope | Inspected prerequisite | Candidate and verification |
|---|---|---|
| FR-69, UC-25, SC-FR-69 | [PR #63](https://github.com/yalcinfu22/SynapseITU/pull/63) at `b7448d687418f5615aaedcb2d68bd894f2358a57` | The UI uses the original list and detail contracts, including the bare array for recent runs. The isolated bridge mounts Amr's actual GET-only router behind the existing active-admin guard. Its SQL uses the shared asyncpg-backed session in a read-only transaction with a statement timeout. Controlled connection doubles exercise the exact router source. |
| FR-04, N-08, UC-01 | [Issue #76 ownership agreement](https://github.com/yalcinfu22/SynapseITU/issues/76#issuecomment-7457630569), existing `app/auth/verification_store.py` | Implements a paged pending queue, detail and confirmed approval or denial against a transaction-scoped repository. The published verification work supplies no authoritative manual request store. With the adapter absent, the review routes return 503. Controlled transactions test approval, denial, stale state and rollback. |
| FR-14, US-10 | [PR #88](https://github.com/yalcinfu22/SynapseITU/pull/88) at `69eae4868d59f52c503bcc2ebd3e756c93c9f089`, `credit_allowance.up.sql`, `credit_ledger.up.sql` | The report reads fixed-size aggregates for one UTC month from the allowance and ledger sources. CV run states are all-time because `credit_cv_runs` has no timestamp. Provider token counts stay unavailable because `app/ai/usage.py` exposes a logging sink, with no approved persisted report source. |
| FR-15, US-10 | `dev` at `fb86920cd4ad8b205acab2886c284c02f39f01c4`, shared settings, `app/ai_search` | Reads the stored `ai_search` switch on new isolated requests. Disabled, missing or malformed values produce the service's existing `switch_off` result before downstream composition. Controlled provider and reservation counters verify the service's early-return contract. |

## Manual verification adapter

Ahmed owns creation of the pending request after the documented mail failure
and the resend and token lifecycle. The administration adapter must provide
the latest request, its mailbox, proof of exhausted pre-submission delivery
attempts and a guarded decision update. Four total attempts represent the
initial attempt plus three retries. Uncertain or superseded attempts are
ineligible. The queue exposes only request ID, account ID and creation time.

The decision takes membership lock `(411, 22)`, locks the acting administrator
and affected user, then locks the failed request before changing it. The
adapter must fence new attempts and resends using the same account-before-
request order and use the supplied SQLAlchemy transaction. Approval requires
the same current mailbox, an active unverified Student or Owner, and a current
institution-domain match. The transaction rechecks the acting administrator's
latest JTI, records the decision, updates `verified_at` and `institution_id` on
approval, and appends the required audit record. Denial leaves the account
unverified and records the decision. It does not introduce an account ban or
change the ordinary proof-based verification policy.

## Usage and feature switches

Allowance rows report used and reserved counts. Reservation states by feature
are separate from CV run records. Only positive treasury entries for
`cv_charge` count as CV Adaptor expenditure, so holds and refunds are excluded.
Unknown feature strings are combined into “Other.” An available empty
aggregate is zero. An unavailable source is null.

| Feature | Current boundary | Remaining integration |
|---|---|---|
| AI search | Merged service checks `ai_search` before CV lookup, allowance reservation, embeddings or ranking. | The enabled route still depends on the CV summary and allowance adapters. |
| Chatbot | [PR #93](https://github.com/yalcinfu22/SynapseITU/pull/93) at `fa3be641d7581f7bd16b58617bb5d4f95a254bc3` checks `chatbot` before reserve and gateway. [PR #95](https://github.com/yalcinfu22/SynapseITU/pull/95) at `2bec508f63982933b055311734c3b04cf10d17dc` leaves its API unwired. | Ahmed's composition should supply `SettingsReader` through its existing feature-switch port. The merged #59 tool catalog is a read tool, not a model-call entry point. |
| CV summary | [PR #65](https://github.com/yalcinfu22/SynapseITU/pull/65) at `4c94ad639bdd0c0f536e0cc28b8b6d8dd5f348e9` provides a standalone gateway call. | Ahmet Yusuf (WBS-4.2) must check `cv_summary` at its enqueue/dispatch boundary before a model call; preserve the core service and consent contract. |
| CV Adaptor | #88 records reservations and debit/refund outcomes. Its policy includes the CV Adaptor switch. | Ahmet Yusuf (WBS-4.1) can use Amr's existing CV runner with `SettingsReader` as `PostgresCredits.policy_reader`. The runner checks `cv_adaptor_enabled` before reserving or invoking its operation. |
| Discovery and candidate ranking | The inspected dev tree has no callable discovery or owner-ranking pipeline; student opportunity ranking is inside AI search. | Ahmet Yusuf (WBS-8.3) and Ahmed Said (WBS-8.4) must check `discovery` and `candidate_ranking` at the feature boundary before reservations or provider calls. |

A separate local harness ran the exact #93 chatbot service and #88 CV runner
against the current settings reader. Both disabled cases stopped before provider
and reservation calls. The CV runner acquired only its user-row lock. These
checks used controlled ports and do not mount either teammate feature.

## Isolated activation

Install the current review package in the existing isolated HTTPS profile.
Set `SYNAPSEITU_REVIEW_REMAINING_ADMIN=1` for backend composition and the
matching frontend build to expose the review dashboard. Import status
additionally requires `SYNAPSEITU_REVIEW_IMPORT_STATUS=1`, the import package
from #63 on the app's module path and the importer tables in the verified
disposable fixture. Usage additionally requires
`SYNAPSEITU_REVIEW_AI_USAGE=1` and the reviewed #88 tables. The explicit
manual-queue injection remains pending on WBS-1.2. The flags do not register
migrations, configure an importer worker or enable production routes.

The dashboard links only to credential-free HTTPS URLs and displays the
importer's structured status/class reasons. The original importer logs
read failures by exception type. Default responses remain sanitized. The
review still needs authorized PostgreSQL validation and isolated browser
acceptance against the actual prerequisites.

## WBS-16.5 AI use

Codex used an OpenAI GPT-6-family model for contract inspection, implementation,
backend and frontend tests, build validation and this document. The contributor
supplied the requirements, approved moderation tree and safety boundaries and
reported independent ChatGPT verification of the preceding work. No contributor
manual implementation or test execution was recorded in this unit. Validation
used an ordinary cached lockfile install to resolve the prior linked-dependency
Turbopack issue. The initial pinned CV-runner double supplied booleans for numeric
settings. The corrected double supplies switches only, so the actual reader uses
its numeric defaults. Human effort was not recorded, and exact AI token counts
were unavailable.
