# In-app notification contracts

WBS-12.1 owns the in-app inbox, unread state, preferences and delivery (FR-61–63, US-47, US-48, SC-FR-62 and UC-17). The notification, preference and outbox tables remain logical contracts. This unit defines a service and adapters' obligations.

## Producers and proposed categories

Only IDs, timestamps and allowed enum values enter the outbox payload. The service validates each topic's JSON shape independently. Topic and category names below are proposals, except the existing local moderation payload and event key.

| Producer and trigger | Topic / preference category | Stable notification identity and destination |
| --- | --- | --- |
| WBS-6.1 application status history (#73) | application.status_changed / application_status | Use the durable ApplicationEvent ID for each transition. The object is the application. Notify the student for a decision or status change, and the owner for submission under FR-30. Agree how the existing callback will obtain the history ID. |
| WBS-9.1 post_created (#70/#71) for an answer to a question | board.answer_created / answers | Use the reply ID. The object is the reply, which opens in its thread. Notify the question author. Agree eligibility and self-notice behavior with Yavuz. The answer_accepted and report_created hooks have separate purposes. |
| WBS-6.1 interest_request_sent and interest_request_decided (#74) | interest.changed / interest_requests | Use the request ID and phase (sent, accepted, declined, withdrawn). Notify the receiver for a send and the other party for a decision. Confirm withdrawal notifications with Yavuz. |
| WBS-12.1 deadline producer, coordinated with WBS-5.1/6.1 | deadline.approaching / deadlines | Use the opportunity ID and normalized UTC deadline instant. The object is the opportunity. |
| WBS-2.2 resolution | moderation.outcome / moderation_outcomes | Preserve the existing moderation:<report UUID> key and report_id, recipient_id and outcome (post_hidden or user_warned). This points to a future recipient-scoped outcome view. Confirm its route with Furkan and retain the Admin report authorization boundary. |
| WBS-11.1 paid boost settlement (UC-16, logical ledger contract) | boost.settled / question_boosts | Use the settlement transaction ID and link to the question. Notify the paid answerer. Agree the durable hook and settlement cases with Amr. |

The current draft proposes enabled defaults for absent preference rows and checks the effective preference at delivery time. Changes do not remove existing notices. Delivery also treats suspended accounts as unavailable. Review those defaults and unavailable-recipient semantics with the team. Opportunity announcements depend on the contingent feature. N-05 requires deletion confirmation before revocation and erasure, or through the confirmed email channel. Coordinate that flow with account deletion. Do not enqueue an ordinary notification that requires retaining erased data.

## Persistence, inbox and recovery

- Serialize recipient eligibility, the preference lookup and the insertion with deletion and preference updates. Persist the canonical event key under the unique (recipient_id, event_key) constraint. For fan-out, the producer can scope outbox row identity by recipient while the consumer retains the canonical notification identity. Preserve the moderation producer's current single-recipient key. Purge or scrub affected outbox payloads during account erasure and never reuse recipient IDs.
- Count unread items from rows with null read_at. Insert unread once. Open and mark-read check the recipient and set read_at only on the first call. The inbox uses (created_at, id) descending with a strict cursor. Return typed object references and enforce authorization again in the destination module.
- Write outbox events with the producer's state change. Process using a claim or equivalent exclusion protocol. Acknowledge created, duplicate, disabled and unavailable results as terminal. Commit the handling result with outbox completion, or persist an equivalent terminal receipt for retries, including skipped results. This prevents a later preference change from reviving a skipped event after an acknowledgement failure.
- On a transient failure, roll back and allow at most three retries after the initial attempt (NFR-18). Persist attempt count and retain exhausted events for investigation and controlled recovery without including private payloads in operational logs. Invalid payloads need investigation instead of repeated attempts. Agree on status representation, the claim/ack transaction boundary, retry timing and worker ownership with Amr and Furkan. No scheduler or outbox adapter is provided here.

## Approaching deadlines

For each eligible recipient, propose enqueueing when 0 < deadline minus current time ≤ 48 hours. Repeated scans for the same opportunity, recipient and UTC deadline collapse to one event. A changed effective deadline can create a distinct event. Before enabling delivery, agree how to revalidate canceled or rescheduled deadlines, which students qualify, and which timezone applies when an upstream deadline has only a date. Test scheduler boundaries, atomic claims, deletion races, concurrent inserts and preference races in PostgreSQL.
