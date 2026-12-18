# Account erasure review · FR-09

This review-only backend stacks on [#133](https://github.com/yalcinfu22/SynapseITU/pull/133). It adds an unnumbered erasure draft and reuses the auth persistence contract. Review the deletion-only diff against #133.

## Requirement and confirmation

FR-09 and UC-20 in RequirementsSpec.md require explicit confirmation and the current password. They describe erasing personal data, revoking tokens, creating a record without personal data, sending confirmation and returning to the start page. N-05 and FR-61 put in-app confirmation before revocation/erasure or allow delivery through confirmed email. UC-20 places confirmation after erasure and revocation. Appendix A US-06 / SC-20 requires erasure of the profile, CV and summary and subsequent login denial. It supplies no additional confirmation timing or retention rule. The timing conflict is in the main specification. Do not interpret that silence as approval to keep an address or enqueue a message the user cannot open.

The review router requires a team-approved StageConfirmation adapter and has no default. Both that adapter and PrepareErasure receive the same open SQLAlchemy transaction. They must raise a sanitized deletion_blocked result whenever an applicable policy is unavailable. StageConfirmation can validate an existing approved pre-erasure acknowledgement or stage an approved confirmed-email workflow that does not retain deleted personal data. It must not send mail while the transaction is open. Dropping an inbox row into a transaction that removes its recipient does not acknowledge delivery. The HTTP response is a receipt for the database outcome, not the outstanding N-05 confirmation channel. The UI lets the user read that receipt and then return to the start page.

## Deletion and ownership matrix

| Record and source | Owner and treatment | Gate |
| --- | --- | --- |
| users, auth_sessions and auth_tokens in 001 and auth-sessions.up.sql | WBS-1.1. Revalidate the live bearer and hash, revoke all credentials in the transaction, and delete the user and dependent session, refresh, verification and reset rows. Record only a random deletion event ID and time. | Verification and recovery mail already in progress require explicit disposition. |
| student_profiles in 001 and profile design in schema-design.md | WBS-3.1. Delete the profile and its JSON sections. The current 001 account row holds owner name and institutional association. No separate owner-profile persistence is visible in the inspected chain. | Any further profile store, cache or export needs an approved erasure adapter. |
| cv_documents, summaries, embeddings and adaptations in schema-design.md and data-contract.md | WBS-3.1/4.2 and adaptation owner. Delete metadata, derived text and vectors, remove immutable private storage targets, and cancel in-flight processing. CV Summary at 4c94ad6 generates results and explicitly does not store files or schedule jobs. | No approved storage adapter can enumerate paths or replicas. Require immutable non-reused UUIDs, authoritative ownership mapping and isolation from upload, compute and backup writers. |
| Applications and interest requests in merged 005/006 | WBS-6.1. Delete departing students' applications and history and both parties' interest requests, including pending requests, by cascade. Surviving application events null the actor FK. No business outcome or owner notification is required. | WBS-12.1 must handle delivered notices pointing to deleted requests (the request API returns 404). |
| opportunities, embeddings, boards and posts in merged 001–004 and search revision 010 | WBS-5.1/9.1. Block erasure when any opportunity is owned (`owner_has_opportunities`); transfer or archive rules are deferred beyond release. Retain posts with author_id set to NULL, without automatic text edits. Deleted-author replies cannot be accepted (`answer_author_deleted`). Keep search documents and embeddings derived from title/body; no search queries are stored. | Retained free text may still identify people; do not claim complete anonymization of content. |
| reports, moderation, votes and memberships in merged 004 and #71 | WBS-9.1 / WBS-2.2. Cascade votes/memberships, updating scores accordingly. Retain reports and reasons with reporter_id and target_user_id set to NULL where applicable. | A report on a deleted user becomes target-less; #176 permits only dismissal for that case. |
| Credit balances, ledger, boost and CV run/reservation records in #172 | WBS-11.1. Detach a settled user from the opaque credit account and keep the balanced entries, transaction keys, and zeroed escrows intact. Delete settled operational rows with restrictive user FKs. | Block while credit or escrow balances, quota, paid runs, boosts, or unsettled payouts remain. Block if retained account, transaction, or reward keys identify the user. |
| AI usage, runs, tracing and provider data in schema-design.md, ADR-0001/0002 and NFR-06/07 | AI feature owners / WBS-15.3. Cancel/fence work, redact personal payloads, purge account-scoped summaries and traces, and retain only approved anonymized aggregate or operational data. | #88 allowance counters and reservations are concrete. A complete AI-run/trace/provider purge adapter and retention policy are pending. No provider is called by this unit. |
| Notifications, preferences, receipts and pending outbox in the shared delivery revision 011 (#174) | WBS-12.1. Delete recipient preferences, receipts and inbox rows. Allow the reviewed FK trigger to scrub selected subject-bound pending payloads. Reject deletion if a subject-bound dispatch is already active. | Source-side notifications delivered to other recipients and subjectless reset intents are outside the FK. The owning adapter must fence dispatch and scrub/cancel any linked non-FK payload before enabling deletion. |
| admin_audit_events in admin-settings-audit.up.sql | WBS-2.2. Keep the immutable audit history. Deny deletion of any account referenced as admin_id, including a former administrator. Current administrators are outside UC-20 and blocked, so the last active administrator cannot be removed by this path. | No change to ON DELETE RESTRICT or the audit trigger. A separate reviewed governance and retention path is required for former administrators, retained target references and administrators seeking erasure. |

The test fixture uses the exact merged `001–007, 010` SQL at `c4a1ade`, the #133 auth draft,
the #134 audit draft and the #174 shared delivery SQL. It reads the owning revisions from Git
without copying them into this branch.

## Transaction and API

The review-only POST /auth/account-deletions takes confirmed true and the current password. The shared auth guard and BrowserTransport reject unauthenticated, suspended or untrusted-origin requests. Students and opportunity owners are the UC-20 actors. The exact password is verified outside database write locks using the bounded Argon2id pool. Acquire advisory lock (411, 22) before taking FOR UPDATE on the user row. Deletion needs this lock to exclude new foreign-key references through the ownership checks and commit. Then recheck the JWT JTI, session time, role, suspension and original password hash with fresh time. Lock pending recipient jobs before checking dispatch. This serializes with membership changes and with login, refresh and recovery writes which take the same user row lock. A concurrent reset or refresh can invalidate the request. A duplicate cannot delete or log twice.

The module planner must confirm all relevant stores and apply approved transactional deletes, content scrubs and dispatch cancellation. There is no permissive planner or confirmation adapter. Known owner opportunities, active subject-bound dispatch and audit references are blocked before the callbacks. Failure rolls back revocation, database erasure, log and durable jobs together. Unknown driver details are dropped before returning an API error. Auth and body validation use ADR-0004. The route remains unmounted in both the default and isolated app factories.

A committed operation returns 201 deleted when no external file remains to queue, or 202 deletion_in_progress when the database change committed and external cleanup is pending. The browser sends one fenced POST under its Web Lock using the latest bearer. On an acknowledged deletion the backend clears the refresh cookie and the browser invalidates the shared session marker. A timeout or unconfirmed outcome never triggers automatic retry and does not claim success. Any status display after logout is local to the page. No public job status token or contact data is kept for polling.

The user row lock can deadlock with a concurrent reply in the departing user's own thread:
boards may hold the thread lock while waiting for the user row, while deletion waits to
null post authors. PostgreSQL aborts one transaction. Deletion returns 503
(`deletion_unavailable`) if aborted; an aborted reply may return 500. Yavuz accepted this
rare risk as non-blocking for this release. No lock-order change is included here.

## Durable file erasure

The separate account-erasure up/down SQL draft requires shared delivery revision 011 and the auth persistence schema. It does not create a second outbox. It uses the shared outbox claim ID/fence and retry budget (initial attempt plus at most three retries, NFR-18). A sidecar stores the opaque object UUID and an FK to the event key. The queue keeps an empty generic payload and no departing-user link. PrepareErasure must capture these IDs before the transaction removes ownership metadata. The transaction can roll back both the deletes and the jobs. The worker calls a supplied idempotent remove-if-present adapter outside the transaction with a 30-second wait bound. Provider absence is success. On stale claims only the current claimant may acknowledge. Exhaustion keeps the sidecar for authorized reconciliation and does not mark the file erased. Rollback of the draft refuses while a target still needs reconciliation.

There is no approved persistent file-storage adapter, erasure dispatcher, manual reconciliation policy or N-05 workflow in this change. Do not expose the deletion router until those, schema placement, coverage of all private stores and authorized disposable database acceptance are reviewed. No mutation touched SMTP, production routing, teammate schemas or active migrations.

## Credits erasure handoff

Compose `prepare_credit_erasure` into the server-owned `PrepareErasure` adapter. It uses the
same session as account deletion and does not commit. It locks the user, then tries the
credit account lock without waiting. An in-flight posting rolls back the deletion attempt.
The account link and settled operational rows are changed only after the blockers pass.
Allowance records then cascade with user deletion. Append-only ledger entries are preserved.
Profile reward keys and upvote keys can contain user UUIDs, including on another user's
account. These cases stay blocked until the credits owner approves an immutable-history
retention strategy.

Before mounting, #172 must land its allowance and ledger migrations and credits writers must
reject stale account keys. The current low-level transfer can use a resolved account key
without checking that its user link is still active under lock. Amr should confirm the writer
fence and coordinate #174's shared-outbox order. Pending credit payouts block deletion until
the credit source records handoff. Pending shared notifications remain subject to the
deletion outbox policy.

## Activation dependencies

- **Auth, verification and notification owners (#133, #153, #174)** agree on erasure timing and
  the N-05 confirmation channel, including dispatch already in flight and subjectless recovery
  intents. The retirement of a notice must cover payloads, indirect references and recipients in
  other modules. The account-deletion response is only a database receipt.
- **Profile/CV and AI owners** provide approved data enumeration, concurrency fencing, storage
  removal and retention rules. The original file-erasure writer and worker are in
  `50180d7:backend/app/outbox.py`. Integrate them with the shared outbox owner after the private
  storage adapter and reconciliation policy are agreed. This branch injects the writer and keeps
  the worker unwired.
- **Applications, opportunities, boards and search:** [Yavuz's module-owner review](https://github.com/yalcinfu22/SynapseITU/pull/179#pullrequestreview-6417284444)
  confirms the matrix above. No additional planner action is required for his modules beyond
  the ownership block. WBS-12.1 still owns stale notification destinations.
- **Credits, admin and database owners (#172 and #134)** confirm ledger and audit retention,
  ownership restrictions, final migration order and one shared outbox schema. Preserve immutable
  audit records. An admin audit actor reference blocks self-service deletion even after demotion.

For focused host testing, enable `SYNAPSEITU_TEST_POSTGRES=1` against disposable loopback
PostgreSQL with pgvector and run the deletion unit/API and erasure storage tests. Controlled
confirmation and file-job writers verify transaction boundaries and payload shape. They do not
deliver notifications or remove real files.
