# Account erasure review · FR-09

The self-service route is unmounted. The review tests apply the current Alembic chain
and then the unnumbered erasure SQL in `backend/migrations/drafts`. Both drafts reuse
the shared outbox from revision `011`. The database owner must approve the final Alembic
position after the policy is agreed. The reviewed chain currently has one head,
`profile_languages`, after `institution_info`, `opportunity_details`, `notification_email`, `chat_conversations`, `cv_adaptations`, `ai_usage`, allowance leases and import
failure notices.

FR-09 and UC-20 require explicit confirmation and the current password. The isolated
HTTP acceptance flow returns only the receipt status and persists no address for
confirmation. The notification owner still needs to approve the N-05 in-app workflow
and timing. The router requires the confirmation adapter before activation.

## Deletion and ownership matrix

| Record and source | Owner and treatment | Gate |
| --- | --- | --- |
| users, auth_sessions and auth_tokens in 001 and auth-sessions.up.sql | WBS-1.1. Revalidate the live bearer and hash, revoke all credentials in the transaction, and delete the user and dependent session, refresh, verification and reset rows. Record only a random deletion event ID and time. | Verification and recovery mail already in progress require explicit disposition. |
| student_profiles in 001 and profile design in schema-design.md | WBS-3.1. Delete the profile and its JSON sections. The current 001 account row holds owner name and institutional association. No separate owner-profile persistence is visible in the inspected chain. | Any further profile store, cache or export needs an approved erasure adapter. |
| cv_documents, summaries, embeddings and numbered cv_adaptations | WBS-3.1/4.2 and adaptation owner. An active reserved run blocks deletion. Settled runs cascade through adaptations, claims and suggestions. The document-delete trigger queues the current file in the existing CV journal; the cleanup worker owns current, staged and retired files. | Verify deployment storage identity and owner-approved reconciliation for exhausted files and provider dispatches. No settled result may publish after account removal. |
| Applications and interest requests in merged 005/006 | WBS-6.1. Delete departing students' applications and history and both parties' interest requests, including pending requests, by cascade. Surviving application events null the actor FK. No business outcome or owner notification is required. | WBS-12.1 must handle delivered notices pointing to deleted requests (the request API returns 404). |
| opportunities, embeddings, boards and posts in merged 001–004 and search revision 010 | WBS-5.1/9.1. Block erasure when any opportunity is owned (`owner_has_opportunities`); transfer or archive rules are deferred beyond release. Retain posts with author_id set to NULL, without automatic text edits. Deleted-author replies cannot be accepted (`answer_author_deleted`). Keep search documents and embeddings derived from title/body; no search queries are stored. | Retained free text may still identify people; do not claim complete anonymization of content. |
| reports, moderation, votes and memberships in merged 004 and #71 | WBS-9.1 / WBS-2.2. Cascade votes/memberships, updating scores accordingly. Retain reports and reasons with reporter_id and target_user_id set to NULL where applicable. | A report on a deleted user becomes target-less; #176 permits only dismissal for that case. |
| Credit balances, ledger, boost and CV run/reservation records in #172 | WBS-11.1. Detach a settled user from the opaque credit account and keep the balanced entries, transaction keys, and zeroed escrows intact. Delete settled operational rows with restrictive user FKs. | Block while credit or escrow balances, quota, paid runs, boosts, or unsettled payouts remain. Block if retained account, transaction, or reward keys identify the user. |
| AI usage, runs, tracing and provider data in schema-design.md, ADR-0001/0002 and NFR-06/07 | AI feature owners / WBS-15.3. Cancel/fence work, redact personal payloads, purge account-scoped summaries and traces, and retain only approved anonymized aggregate or operational data. | #88 allowance counters and reservations are concrete. The gateway owner confirmed aggregate usage has no account ID or text. Account-scoped provider dispatch and AI search still require owner sign-off. No provider is called by this unit. |
| Notifications, preferences, receipts and pending outbox in the shared delivery revision 011 (#174) | WBS-12.1. Delete recipient preferences, receipts and inbox rows. Allow the reviewed FK trigger to scrub selected subject-bound pending payloads. Reject deletion if a subject-bound dispatch is already active. | Source-side notifications delivered to other recipients and subjectless reset intents are outside the FK. The owning adapter must fence dispatch and scrub/cancel any linked non-FK payload before enabling deletion. |
| conversations, chat_messages and chat_turn_receipts in revision chat_conversations | WBS-10.3. The student FK cascades conversations and receipts; messages cascade with conversations. The migrated acceptance covers these tables. | Chat owner must confirm provider dispatch, cache and retention policy beyond these rows before activation. |
| admin_audit_events in admin-settings-audit.up.sql | WBS-2.2. Keep the immutable audit history. Deny deletion of any account referenced as admin_id, including a former administrator. Current administrators are outside UC-20 and blocked, so the last active administrator cannot be removed by this path. | No change to ON DELETE RESTRICT or the audit trigger. A separate reviewed governance and retention path is required for former administrators, retained target references and administrators seeking erasure. |

## Transaction and API

The review-only POST /auth/account-deletions takes confirmed true and the current password. The shared auth guard and BrowserTransport reject unauthenticated, suspended or untrusted-origin requests. Students and opportunity owners are the UC-20 actors. The exact password is verified outside database write locks using the bounded Argon2id pool. Acquire advisory lock (411, 22) before taking FOR UPDATE on the user row. Deletion needs this lock to exclude new foreign-key references through the ownership checks and commit. Then recheck the JWT JTI, session time, role, suspension and original password hash with fresh time. Lock pending recipient jobs before checking dispatch. This serializes with membership changes and with login, refresh and recovery writes which take the same user row lock. A concurrent reset or refresh can invalidate the request. A duplicate cannot delete or log twice.

The module planner must confirm all relevant stores and apply approved transactional deletes, content scrubs and dispatch cancellation. There is no permissive planner or confirmation adapter. Known owner opportunities, active subject-bound dispatch and audit references are blocked before the callbacks. Failure rolls back revocation, database erasure, log and durable jobs together. Unknown driver details are dropped before returning an API error. Auth and body validation use ADR-0004. The route remains unmounted in both the default and isolated app factories.

A committed operation returns 201 deleted when no external file remains to queue, or 202 deletion_in_progress when the database change committed and external cleanup is pending. The browser sends one fenced POST under its Web Lock using the latest bearer. On an acknowledged deletion the backend clears the refresh cookie and the browser invalidates the shared session marker. A timeout or unconfirmed outcome never triggers automatic retry and does not claim success. Any status display after logout is local to the page. No public job status token or contact data is kept for polling.

The user row lock can deadlock with a concurrent reply in the departing user's own thread:
boards may hold the thread lock while waiting for the user row, while deletion waits to
null post authors. PostgreSQL aborts one transaction. Deletion returns 503
(`deletion_unavailable`) if aborted; an aborted reply may return 500. Yavuz accepted this
rare risk as non-blocking for this release. No lock-order change is included here.

## Cleanup and activation

- CV files stay in `cv_file_intents`. The deletion result remains pending when CV file
  cleanup or summary dispatch obligations remain. The CV worker removes files from the bound
  private volume. Exhausted work and unresolved dispatches survive for authorized reconciliation.
- Other approved immutable file targets can use the shared outbox adapter. It stores an opaque
  UUID in a sidecar, uses the existing claim fence and four-attempt budget, and clears the sidecar
  only after a current claim confirms removal. The draft downgrade refuses unresolved targets.
  No production storage adapter or dispatcher is configured for other file stores.
- Settled opaque credit accounts can detach under the same transaction. The ledger rejects new
  transfers through detached keys and accepts an exact historical replay without posting again.
  Identifying immutable history, including profile and upvote reward keys containing a user UUID,
  blocks deletion until the credits owner approves a retention or anonymization strategy.
  The production reward methods now lock both the beneficiary and, for upvotes, the voter
  through the caller's transaction, including zero-value events. This fences a source
  writer against an erasure that has already passed the identifying-key check.
  An inactive reward participant during an upvote produces HTTP 409
  (`vote_reward_unavailable`) and rolls back the vote and reward transaction.
  Unrelated ledger errors retain their existing error handling.
  Unsettled quotas, charges, boosts and payouts also block.
- The shared outbox handles recipient-bound notices and active verification dispatch. The
  notifications owner still owns indirect or stale destinations, in-flight acknowledgement,
  and the final N-05 receipt policy. #197 stores reset intents without a subject. The auth owner
  must confirm the treatment of a Mailpit/SMTP send already in progress when the account is erased.
- Preserve the admin audit restriction and the opportunity owner block. Confirm the deployed
  private storage identity and the reconciliation path for uncertain CV Summary dispatches.
  The adaptation, chat and notification owners still need to confirm provider dispatch,
  cache, indirect notice, confirmation and retention rules. The standalone Discovery
  route and reader reject a deleted account even when a request was admitted at the
  main gateway before deletion; deployed in-flight provider work still needs owner review.

## Combined acceptance

The PostgreSQL acceptance test applies the current `profile_languages` Alembic head and the
unnumbered erasure SQL. It mounts deletion only in the test app, which uses the merged #205
profile and CV Summary runtime, an identity-bound private directory, and an offline model.

The test patches the profile, uploads a PDF, reads the ready summary, and replaces the CV.
It deletes the account while the replacement summary request is in flight. After the simulated
lost response, the worker cannot retry or publish the stale result. The dispatch receipt and
exhausted cleanup intent remain for reconciliation. The runtime cleanup worker removes the
retired, current and staged files. The test also verifies password and session revocation,
preservation of balanced ledger entries, and idempotent replay after detachment.
The reset worker clears a queued reset after account deletion without sending mail.
