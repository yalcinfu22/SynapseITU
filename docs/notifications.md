# In-app notification contracts

WBS-12.1 owns the in-app inbox, unread state, preferences and delivery (FR-61–63, US-47, US-48, SC-FR-62 and UC-17). The local integration implements the PostgreSQL repository, shared outbox and an unmounted API. The [delivery DDL](database-design/drafts/delivery.up.sql) is a review draft. Deployment and producer wiring remain pending.

## Producers and proposed categories

Only IDs, timestamps and allowed enum values enter notification payloads. The service validates each topic's JSON shape independently. Topic and category names below are proposals, except the existing local moderation payload and event key.

| Producer and trigger | Topic / preference category | Stable notification identity and destination |
| --- | --- | --- |
| WBS-6.1 application status history (#73) | application.status_changed / application_status | Both #73 callbacks receive the history row in the application transaction. Use its ID for the transition. Notify the owner on submission or student withdrawal, and the student on every other change. Link to the application. |
| WBS-9.1 post_created (#70/#71) for an answer to a question | board.answer_created / answers | Notify the question author only for a reply to a question. Skip discussion replies, self-replies and deleted authors. Use the reply ID for identity and navigation. Credits own answer acceptance and vote changes; reports go to the admin queue. |
| WBS-6.1 interest_request_sent and interest_request_decided (#74) | interest.changed / interest_requests | Use request ID and phase. Notify the receiver on send or withdrawal and the sender on acceptance or decline. Read the decision phase from request.status and link to the request. |
| WBS-12.1 deadline producer, coordinated with WBS-5.1/6.1 | deadline.approaching / deadlines | Use the opportunity ID and normalized UTC deadline instant. The object is the opportunity. |
| WBS-2.2 resolution | moderation.outcome / moderation_outcomes | Preserve the existing moderation:<report UUID> key and report_id, recipient_id and outcome (post_hidden or user_warned). This points to a future recipient-scoped outcome view. Confirm its route with Furkan and retain the Admin report authorization boundary. |
| WBS-11.1 paid boost settlement (UC-16, logical ledger contract) | boost.settled / question_boosts | Carry the stored `question-settled:<question_id>` key unchanged. Validate it against the question UUID and deduplicate by recipient and source key. Link to the question. |

Credit handoff (#88): `paid_boost_from_credit_row(row)` projects the recipient, question and source key from `credit_notification_outbox`. `amount` is the boost payout plus the accepted-answer reward; the producer also writes `boost_payout_amount`. A positive payout returns the `boost.settled` event. A reward-only row (payout 0) returns none, and `forward_paid_boost` acknowledges it without creating a notification. The paid handoff and the acknowledgement share one transaction and take the recipient's `users` row `FOR KEY SHARE NOWAIT`. The worker runs the bridge only with `paid_boosts=True`, which `SYNAPSEITU_DELIVERY_PAID_BOOSTS=1` sets. It is off by default and `compose.yml` pins it to `0`.

The current draft proposes enabled defaults for absent preference rows and checks the effective preference at delivery time. Changes do not remove existing notices. Delivery also treats suspended accounts as unavailable. Review those defaults and unavailable-recipient semantics with the team. Opportunity announcements depend on the contingent feature. N-05 requires deletion confirmation before revocation and erasure, or through the confirmed email channel. Coordinate that flow with account deletion. Do not enqueue an ordinary notification that requires retaining erased data.

## Persistence, inbox and recovery

- Serialize recipient eligibility, the preference lookup and the insertion with deletion and preference updates. Persist the canonical event key under the unique (recipient_id, event_key) constraint. For fan-out, the producer can scope outbox row identity by recipient while the consumer retains the canonical notification identity. Preserve the moderation producer's current single-recipient key. Purge or scrub affected outbox payloads during account erasure and never reuse recipient IDs.
- Count unread items from rows with null read_at. Insert unread once. Open and mark-read check the recipient and set read_at only on the first call. The inbox uses (created_at, id) descending with a strict cursor. Return typed object references and enforce authorization again in the destination module.
- Write outbox events with the producer's state change. Process using a claim or equivalent exclusion protocol. Acknowledge created, duplicate, disabled and unavailable results as terminal. Commit the handling result with outbox completion, or persist an equivalent terminal receipt for retries, including skipped results. This prevents a later preference change from reviving a skipped event after an acknowledgement failure.
- On a transient failure, roll back and allow at most three retries after the initial attempt (NFR-18). Persist attempt count and retain exhausted events for investigation and controlled recovery without including private payloads in operational logs. Invalid payloads need investigation instead of repeated attempts. Agree on status representation, the claim/ack transaction boundary, retry timing and worker ownership with Amr and Furkan. The PostgreSQL adapter implements this contract locally. Worker deployment and the deadline scheduler remain pending.

## Approaching deadlines

For each eligible recipient, propose enqueueing when 0 < deadline minus current time ≤ 48 hours. Repeated scans for the same opportunity, recipient and UTC deadline collapse to one event. A changed effective deadline can create a distinct event. Before enabling delivery, agree how to revalidate canceled or rescheduled deadlines, which students qualify, and which timezone applies when an upstream deadline has only a date. The worker must recheck the authoritative deadline and recipient eligibility at dispatch; a stale queued deadline alone cannot authorize a reminder. The scheduler still needs boundary and cancellation tests against authoritative deadlines.

## Transaction and worker handoff

Pass the producer's open SQLAlchemy session to `enqueue_notification(db, topic, json_payload)`. It validates the topic-specific shape, normalizes deadline instants to UTC and derives the queue key from the topic, recipient and canonical notification identity. A replay with different content raises an error. Propagate that error out of the producer transaction so its business change also rolls back.

`PostgresOutbox.process_notification()` takes one five-minute lease with `FOR UPDATE SKIP LOCKED`. The claim increments the attempt count and commits. A second transaction locks the recipient and checks the claim ID before writing the receipt, inbox row and queue outcome together. An interrupted transaction leaves the event eligible after lease expiry. The fourth abandoned attempt ends as `exhausted`. Preference updates and delivery take the same recipient lock. Erasure cascades inbox data and receipts and scrubs pending recipient-linked queue payloads. Never reuse a deleted user ID.

For registration, inject `enqueue_verification` into `SqlRegistrationRepository`. For FR-07 recovery, pass `enqueue_reset` to `PasswordRecovery.request`. Each callback uses the auth transaction. Verification queues only the user UUID. Recovery queues the independent derivation nonce for both hits and misses. Only the trusted recovery worker with the separate HMAC key can reconstruct the reset credential.

Ahmed's worker supplies `await queue.process_verification(handle)`, where `handle(event_key, VerificationDeliveryIntent)` rechecks the current account and owns token issuance, domain checks and message construction. The registration key identifies the initial verification request for a user. A legitimate resend needs a separate durable request identity, with the same identity on retries. Agree expiry, rate limits and supersession with Ahmed before enabling resends. The recovery handler uses `PasswordRecovery.prepare_delivery(intent)` and completes obsolete requests without sending. Both handlers must finish their database transactions before calling the shared mailer.

The queue commits a dispatch marker before invoking either handler. If a failure definitely precedes SMTP acceptance, the handler may raise `RetryBeforeSend`. Backoff is 10, 20 and 30 seconds, with a maximum of four attempts including the initial one. A timeout, ambiguous handler error or interruption after the marker can mean SMTP accepted the message. Those jobs end as `delivery_uncertain`. Before enabling a worker, agree who may reconcile them, what privacy-safe SMTP acceptance evidence is available and when a fresh request is authorized. Do not automatically replay or extend credentials on an ambiguous acknowledgement. A crash before the first send can therefore also require intervention. SMTP provides no exactly-once guarantee. A supervisor should poll again after idle returns and sanitized storage failures.

Terminal rows retain the hashed event key, fingerprint, topic, attempt count, timestamps and outcome. The payload and subject link are cleared. To investigate without disclosing content:

```sql
SELECT topic, outcome, count(*) FROM outbox_events
WHERE outcome IN ('exhausted', 'invalid_payload', 'delivery_uncertain')
GROUP BY topic, outcome;
```

Before deployment, agree on polling, alert ownership, lease duration relative to handler timeouts, retention of terminal identities and reconciliation authority. Deleting a deduplication record can make replay possible.

## Producer integration decisions

| Source inspected | Adapter handoff and outstanding decision |
| --- | --- |
| #73 `d4787e9`, applications/service.py | Submission and status-change callbacks run after the history insert inside the application transaction. Map `event.id` to `transition_id`, and use `application.id`. Notify the owner on submission and student withdrawal; notify the student on other changes. Use the active `Database.session()` from Yavuz's transaction. |
| #71 `907afdb`, boards/service.py | `post_created(post)` fires for both threads and replies. For a reply, look up its parent question and current author in that transaction before enqueueing. Exclude discussions, self-replies and deleted question authors. Omit post text. |
| #74 `0e5ad93`, applications/interest_service.py | The send and decision hooks run inside the mutation transaction. Map request ID and phase, use `receiver()` on send and `sender()` for accept/decline. Use `receiver()` on withdrawal. Omit the free-text message. |
| #88 `69eae48`, credits/service.py and credit_ledger.up.sql | **O7.** Resolved in the bridge: the producer's source key is preserved, the credit row is claimed, enqueued and acknowledged in one transaction, and `boost_payout_amount` distinguishes paid from reward-only rows. Remaining: composing the credits module and enabling `paid_boosts` in a runtime. |

## Review-only API and tests

Use `create_notification_router(NotificationService(PostgresNotifications(sessions)))` in the test app. All five operations use the shared required-user guard. GET `/notifications` accepts `limit` and paired `after_time` / `after_id`. GET `/notifications/unread-count`, PUT `/notifications/{id}/read`, and GET/PUT preference operations under `/notifications/preferences` scope all data to the authenticated user. PUT a category at `/notifications/preferences/{category}` with a strict boolean `enabled`. Both list responses wrap their rows in the ADR-0004 `items` envelope. Each inbox item carries an object kind and ID for authorized navigation. Production composition, frontend navigation and N-05 deletion confirmation remain separate.

From `backend/`, point the local test environment at a disposable loopback PostgreSQL instance with pgvector, set `SYNAPSEITU_TEST_POSTGRES=1`, `DB_PORT`, `POSTGRES_USER` and `POSTGRES_PASSWORD`, then run:

```sh
uv run --locked --all-groups python -m pytest -c pyproject.toml ../tests/backend/integration/test_delivery_storage.py
```

The fixture creates and drops a fresh database per case. It applies the identity baseline, auth draft and delivery draft. The tests use isolated mail callbacks; they do not contact SMTP.
