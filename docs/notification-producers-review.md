# Notification producer integration review

Baseline `b7e276d6150b917b5b5d4b7139c333a386d118d6`. The current remote heads
matched all five reviewed inputs. The repository keeps teammate code on
its original branches.

| Input | Pinned head | Observed contract |
|---|---|---|
| [PR #70](https://github.com/yalcinfu22/SynapseITU/pull/70) | `44af5a6afd249f7382fca4068108f46227577294` | Boards, posts, same-board parent FK and shared `Database.transaction()` / `session()`. |
| [PR #71](https://github.com/yalcinfu22/SynapseITU/pull/71) | `907afdb4a03cb139af1c045097157aa65e877352` | `post_created(post)` runs inside the transaction. The adapter preserves vote, answer-acceptance and report callbacks for their existing consumers. |
| [PR #73](https://github.com/yalcinfu22/SynapseITU/pull/73) | `d4787e99ce7eea1887b9ac685c4ba71920dc288e` | `application_submitted(application, event)` and `application_status_changed(application, event)` receive the persisted history ID. |
| [PR #74](https://github.com/yalcinfu22/SynapseITU/pull/74) | `0e5ad93b0d99ebc5119b8e664803fba80b50f368` | `interest_request_sent(request)` and `interest_request_decided(request, previous)`; one terminal decision per request. |
| [PR #88](https://github.com/yalcinfu22/SynapseITU/pull/88) | `8fa1c1c` (guard in #115 `a6bd5d3`, which contains it) | `credit_notification_outbox` has `question-settled:<question_id>`, the combined `amount`, `boost_payout_amount` (0 to `amount`) and `delivered_at`. A separate `boost-close:<question_id>` transfer records escrow settlement. |

## Requirements and recipients

| Requirement | Source and stable identity | Recipient or policy |
|---|---|---|
| FR-61, UC-09 and US-47 | Application transition, persisted `ApplicationEvent.id` | Owner on submission or student withdrawal. Student on owner decisions or review. Skip absent owners and self-notices. |
| FR-61, UC-12 and US-47 | `post_created`, persisted reply ID | Visible question's author, excluding the replier and detached authors. Replies to discussions and new threads produce no answer notice. |
| FR-61, UC-10 and US-47 | Interest request ID and sent/accepted/declined/withdrawn phase | Receiver on send and withdrawal. Original sender on accept/decline. The optional message stays in the interest module. |
| FR-61 and UC-17 | Opportunity ID, recipient and UTC deadline instant | Review producer for verified, active students with submitted or under-review applications to published, open opportunities. The 48-hour window excludes reached deadlines. Scheduling stays disabled pending the audience and rescheduling decision. |
| FR-61, N-05 and UC-16 | `question-settled:<question_id>`, scoped to the recipient | A matching positive credit to the answerer and equal debit from that question's escrow prove a payout. The asker cannot receive this notice. |
| FR-61, N-05 and UC-13 | Existing `moderation.outcome` and report ID | Existing hide/warn event reaches the recipient's delivery preference check. |
| FR-63, UC-17 and US-48 | Existing recipient preference and terminal receipt | Delivery checks preferences inside the inbox transaction. Replays cannot resurrect events suppressed by preferences or recipient state. |
| FR-62, UC-17 and SC-17 | Existing recipient-scoped inbox, unread count, read action | Destination links await the relevant frontend routes and access checks. |
| NFR-18 | Existing claim lease and attempt counter | Initial delivery attempt plus at most three retries, with exhausted and uncertain records left observable. |

See [the Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec.md) and [Yavuz's confirmed recipients](https://github.com/yalcinfu22/SynapseITU/pull/86#issuecomment-7457623305).

## Transactions and deployment

Use the same `Database.session` callable as the producer repositories.
`ApplicationNotifications`, `InterestNotifications` and `BoardNotifications`
only enqueue within the live source transaction. The publication candidate
can attach them once the teammate repositories are composed. The application
and board adapters query the owner or parent within that transaction, and
no callback writes its own domain record.

Deadline scans process one 50-row keyset page. For each row, lock the
recipient, recheck the exact occurrence and lock the application and opportunity
before enqueue. Delivery repeats this check under its claim fence. A closed
opportunity, different deadline or withdrawn application becomes a terminal
handled queue item with no inbox notification. Contended source row locks fail
fast and roll back. A failed scan page can restart from the same cursor.
Production activation needs agreement on the audience, whether a rescheduled
deadline warrants a second notice, and scheduler ownership. The current source
stores time-zone-aware timestamps. A date-only upstream source would need its
own timezone decision. Generic consumption excludes deadlines when the
authoritative recheck is absent.

The paid-boost bridge locks one matching credit-outbox row, enqueues the
recipient-scoped notification and sets `delivered_at` in one transaction.
Here `delivered_at` acknowledges the durable handoff to the shared outbox.
The existing inbox worker controls final delivery and preferences. The worker
uses the credit bridge only when explicitly composed with `paid_boosts=True`
and the real #88 tables. A row with `boost_payout_amount > 0` is a paid boost.
A reward-only row (`boost_payout_amount = 0`) is acknowledged without creating
a notification. The bridge takes `FOR KEY SHARE NOWAIT` on the recipient's
`users` row, so a concurrent erasure makes the worker retry instead of waiting
in the opposite lock order, and the source row stays unacknowledged. A failed
acknowledgement raises and rolls the handoff back. [Settlement coordination](https://github.com/yalcinfu22/SynapseITU/pull/86#issuecomment-7488073612)

The inspected frontend has no object page for applications, interest
requests, posts or reporting outcomes. It has opportunity search but no
opportunity object route. A moderator's report page is admin-only, and the
affected recipient cannot use it as a destination. Keep inbox read behavior
available and resolve links against authoritative object permissions when
those pages land. Account-deletion confirmation remains behind the
FR-09/N-05 decision. The current patch adds no email notification categories
or contingent announcements.

## Acceptance

The focused unit suite loads pinned board and application code into temporary
test modules and exercises the real callbacks with controlled repositories
and delivery ports. PostgreSQL cases cover source rollback, replay, preferences
and invalidated deadlines. The existing #88 acceptance case now invokes the
actual paid bridge. It verifies paid and reward-only settlements, rollback when the acknowledgement fails, replay and recipient notification preferences. The credit rehearsal branch also covers the recipient lock conflict and concurrent forwarders.
Use an authorized disposable loopback PostgreSQL with pgvector. From
`backend/`, set `SYNAPSEITU_TEST_POSTGRES=1`,
`SYNAPSEITU_TEST_PRODUCERS_POSTGRES=1` and, for moderation,
`SYNAPSEITU_TEST_MODERATION_POSTGRES=1`. Run the following from the review
worktree with the pinned source Git objects. The real-credit tests skip unless `app.credits` and its two SQL files are
present in the test checkout; the rehearsal overlays the #115 `a6bd5d3` tree.

```text
uv run --locked python -m pytest -q -rs ../tests/backend/integration/test_notification_producer_storage.py ../tests/backend/integration/test_delivery_storage.py ../tests/backend/integration/test_moderation_storage.py
```

## WBS-16.5

OpenAI Codex used a GPT-6-family model for the implementation, debugging,
tests, patch verification and documentation. The contributor supplied the
approved administration tree, scope, prerequisite pins and integration
boundaries and reported the earlier independent ChatGPT review.
Contributor effort covers the contribution, with no measured duration supplied.
Review corrected the disposable preference test to use the storage repository's
actual `save_preference` method. Manual coding and test execution by the
contributor for this unit were unrecorded. Exact AI token counts were unavailable.

## Delivery worker (disabled by default)

`python -m app.delivery_worker [--once]` runs bounded outbox passes. It exits without opening a database connection unless `SYNAPSEITU_DELIVERY_WORKER=enabled`. Configuration is explicit: `DATABASE_URL`, `SYNAPSEITU_RECOVERY_KEY` (64 hex characters), `SYNAPSEITU_PUBLIC_ORIGIN` (https origin; loopback http allowed), `SMTP_HOST`, `SMTP_PORT`, `SMTP_SENDER`, `SMTP_SECURITY` (`tls`, `starttls` or `mailpit`), optional `SMTP_USERNAME`/`SMTP_PASSWORD`, `SYNAPSEITU_DELIVERY_INTERVAL` (1 to 3600 seconds, default 30) and `SYNAPSEITU_DELIVERY_PAID_BOOSTS=1` to read the #88 credit outbox, and `SYNAPSEITU_DELIVERY_DEADLINES=1` to turn deadline scanning on. Scanning is opt-in until the team approves the audience and rescheduling policy (issue #85 requires the feature). Each pass pages through `scan_deadlines` (48-hour window, one transaction per page and per event, stable `deadline:<opportunity>:<deadline>` keys deduplicate repeats), then drains up to 100 events per step, passing `current_deadline` so stale occurrences are discarded and preferences apply at delivery. Scan, delivery and boosts are independent steps: one failing does not stop the others, and the error is raised after they run. `SMTP_SECURITY=mailpit` is accepted only with an `http://localhost` or `127.0.0.1` origin (the adapter itself restricts it to loopback or the `mailpit` host on port 1025 without credentials); `tls` and `starttls` require an https origin. The audience for deadline notices (pending applications of verified, unsuspended students on open published opportunities) is still the draft from `deadlines.py` and needs team agreement, as does reminding again after a rescheduled deadline (a new deadline gives a new key). The opt-in Compose service is `docker compose --profile delivery up delivery-worker`. Claims commit before hand-off and mail is sent outside any transaction. Only a proven pre-submission failure is retried; any other mail outcome stays uncertain. SIGINT/SIGTERM stop the loop and the engine is disposed. Tests use doubles and send no mail. Do not enable it before the delivery migrations and production mail configuration are approved. File erasure (`account.file_erasure`) stays with the gated account deletion work.
