# In-app notification contracts

WBS-12.1 owns the in-app inbox, unread state, preferences and delivery (FR-61–63, US-47, US-48, SC-FR-62 and UC-17). The standalone delivery adapter uses the shared outbox and notification schema prepared for Alembic revision 011.

## Producers and proposed categories

Only IDs, timestamps and allowed enum values enter the outbox payload. The service validates each topic's JSON shape independently. Topic and category names below are proposals, except the existing local moderation payload and event key.

| Producer and trigger | Topic / preference category | Stable notification identity and destination |
| --- | --- | --- |
| WBS-6.1 application status history (#73) | application.status_changed / application_status | Both #73 callbacks receive the history row in the application transaction. Use its ID for the transition. Notify the owner on submission or student withdrawal, and the student on every other change. Link to the application. |
| WBS-9.1 post_created (#70/#71) for an answer to a question | board.answer_created / answers | Notify the question author only for a reply to a question. Skip discussion replies, self-replies and deleted authors. Use the reply ID for identity and navigation. Credits own answer acceptance and vote changes; reports go to the admin queue. |
| WBS-6.1 interest_request_sent and interest_request_decided (#74) | interest.changed / interest_requests | Use request ID and phase. Notify the receiver on send or withdrawal and the sender on acceptance or decline. Read the decision phase from request.status and link to the request. |
| WBS-12.1 deadline producer, coordinated with WBS-5.1/6.1 | deadline.approaching / deadlines | Use the opportunity ID and normalized UTC deadline instant. The object is the opportunity. |
| WBS-2.2 resolution | moderation.outcome / moderation_outcomes | Preserve the existing moderation:<report UUID> key and report_id, recipient_id and outcome (post_hidden or user_warned). This points to a future recipient-scoped outcome view. Confirm its route with Furkan and retain the Admin report authorization boundary. |
| WBS-11.1 paid boost settlement (UC-16, logical ledger contract) | boost.settled / question_boosts | Carry the stored `question-settled:<question_id>` key unchanged. Validate it against the question UUID and deduplicate by recipient and source key. Link to the question. |

Credit handoff (#88/#172): the bridge claims a source row using `FOR UPDATE SKIP LOCKED` and
requires a positive authoritative `boost_payout_amount`. It enqueues the settlement and
acknowledges the source row in the same transaction. A failed handoff rolls back both writes.
Reward-only rows remain with credits for a separate disposition. The notification contains
only the recipient and question IDs and the canonical `question-settled:<question_id>` key.

The current draft proposes enabled defaults for absent preference rows and checks the effective preference at delivery time. Changes do not remove existing notices. Delivery also treats suspended accounts as unavailable. Review those defaults and unavailable-recipient semantics with the team. Opportunity announcements depend on the contingent feature. N-05 requires deletion confirmation before revocation and erasure, or through the confirmed email channel. Coordinate that flow with account deletion. Do not enqueue an ordinary notification that requires retaining erased data.

## Persistence, inbox and recovery

- Serialize recipient eligibility, the preference lookup and the insertion with deletion and preference updates. Persist the canonical event key under the unique (recipient_id, event_key) constraint. For fan-out, the producer can scope outbox row identity by recipient while the consumer retains the canonical notification identity. Preserve the moderation producer's current single-recipient key. Purge or scrub affected outbox payloads during account erasure and never reuse recipient IDs.
- Count unread items from rows with null read_at. Insert unread once. Open and mark-read check the recipient and set read_at only on the first call. The inbox uses (created_at, id) descending with a strict cursor. Return typed object references and enforce authorization again in the destination module.
- Write outbox events with the producer's state change. Process using a claim or equivalent exclusion protocol. Acknowledge created, duplicate, disabled and unavailable results as terminal. Commit the handling result with outbox completion, or persist an equivalent terminal receipt for retries, including skipped results. This prevents a later preference change from reviving a skipped event after an acknowledgement failure.
- On a transient failure, roll back and allow at most three retries after the initial attempt (NFR-18). Persist attempt count and retain exhausted events for investigation and controlled recovery without including private payloads in operational logs. Invalid payloads need investigation instead of repeated attempts. Agree on status representation, the claim/ack transaction boundary, retry timing and worker ownership with Amr and Furkan. The review-only deadline scan and boost bridge reuse this queue. The deployed worker allowlist excludes both topics.

## Approaching deadlines

The [WBS-5.1/6.1 owner review](https://github.com/yalcinfu22/SynapseITU/pull/180#pullrequestreview-6417349795) confirms the audience: verified, unsuspended students with accepted interest (either initiator) and no application in any status for the published, open opportunity. The scanner pages interest rows by ID and rechecks these conditions and the exact UTC deadline under recipient, interest and opportunity locks at enqueue and delivery. The application absence check is repeated at delivery; it is not a lock on a nonexistent application row.

Enqueue when 0 < deadline minus current time ≤ 48 hours. Repeated scans collapse to one event per student, opportunity and UTC deadline. A moved deadline can produce one new reminder when it enters the window; stale occurrences finish without a notice. Contended source rows cause a retry from the same cursor. The recurrence schedule and date-only timezone handling remain activation concerns. Keep automated scans and boost forwarding disabled until #174/#172 land and runtime composition and authorized destinations are reviewed.

Reward-only settlements remain outside the paid boost flow, as agreed by Amr. Their separate disposition remains with credits. An invalid oldest paid settlement may block later rows; confirm source constraints or agree a failure disposition with the credits owner before activation. No boost behavior is changed here.

## Notification-only delivery runtime

On a database with the reviewed delivery schema installed, set
`SYNAPSEITU_NOTIFICATION_DELIVERY=enabled` for the backend and worker. This enables transaction-bound
application and question-answer producers. The flag defaults to disabled while the delivery DDL is
staged as [revision 011](../backend/migrations/pending/011_notification_delivery.py). The wrapper will enter the active chain once #172 lands and revision 009 is available. Opt-in startup checks for the four delivery
tables before installing producer hooks or processing jobs, and fails if any table is missing.

Run `docker compose --profile notifications up notification-worker`, or
`python -m app.delivery_worker --once` from the backend environment to run one bounded pass. The
worker uses `DATABASE_URL` and `SYNAPSEITU_NOTIFICATION_INTERVAL` (default 30 seconds, 1–3600).
It consumes only `application.status_changed` and `board.answer_created`. The interest adapter is
covered in tests and awaits #109 before wiring or dispatch. The inbox HTTP router and destination
authorization remain part of the authenticated runtime integration.

Producers enqueue validated IDs and enum values in their source transaction. The worker commits a
five-minute `SKIP LOCKED` lease, then locks the recipient before checking claim ownership and
writing the receipt, inbox row and queue outcome together. A failed write rolls back that delivery
transaction and the lease makes the intent eligible again. Four abandoned or failed attempts exhaust
the intent. Terminal outcomes clear the payload. Polling logs report failure types only.

For local PostgreSQL coverage, set `SYNAPSEITU_TEST_POSTGRES=1` and run
`pytest ../tests/backend/integration/test_notification_delivery_storage.py` from `backend`.
The tests use disposable databases. On a rehearsal chain with 011 active, they use Alembic to apply the schema. On dev, they exercise the same SQL directly.
