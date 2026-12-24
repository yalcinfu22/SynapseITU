# WBS-11.1 AI allowance and credit options

AI search can pass an `InMemoryAllowance` to its existing `Allowance` port
in development. Use the same instance as the `credit_options_reader` passed
to `create_app`, so the page reads the same counters the service writes.
Supply the admin settings and student credit balance through the two async
callbacks. The initial policy is 10 monthly runs and a 10-credit extra CV
Adaptor run.

- `reserve(student_id, "ai_search", key)` holds one run, or returns `None`
  if the student's shared monthly limit is reached. Other metered features
  use the same student's monthly allowance.
- Only the caller that creates the reservation starts ranking. If the same
  key is already reserved or settled, the AI-search endpoint returns `409`
  with `ai_search_request_already_claimed`. It does not replay results or run
  ranking again. If the owner releases the reservation, a later retry can
  claim a new reservation ID for that key.
- `settle(reservation)` counts the run once. On similarity fallback,
  full-text fallback, failure or cancellation, call `release(reservation)`
  to restore capacity. Repeating a terminal operation keeps the same count.
- `GET /credits/ai-allowance` requires an active, verified student and reads
  only that student's options. It returns `remaining_runs`,
  `credit_balance`, `extra_cv_adaptor_run_cost` and
  `can_buy_extra_cv_adaptor_run`. The credit option applies to the CV
  Adaptor. AI search remains blocked at its limit.

The in-memory adapter scopes runs by calendar month in UTC and is for
development and tests. Production needs a shared PostgreSQL implementation,
the admin settings and credit ledger adapters, and the auth integration.
The application returns 503 for the read route until a reader is configured.

For PostgreSQL, create the student's `ai_monthly_usage` row for the calendar
month if needed, then lock that row with `SELECT ... FOR UPDATE` in the
reservation transaction. Check settled plus reserved runs against the limit
while holding the lock, then reserve capacity before committing. Settlement
moves one reserved run to used. Release returns the reserved capacity. Both
operations must update the same monthly row and be idempotent.

## PostgreSQL adapter

`PostgresAllowance` takes the shared asyncpg pool plus the same settings and
balance callbacks as the in-memory implementation. Pass `PostgresAISearch` to `create_app(postgres_ai_search=...)` with the shared
pool, policy and balance callbacks, and the AI search's eligibility, CV
summary, feature-switch and ranking dependencies. Both HTTP routes use the
same allowance instance. Reservations and monthly
counters persist in PostgreSQL. The credit ledger is separate work. A reservation
that is not settled or released 15 minutes after it was made belongs to a run
that stopped: the next reservation of the same student releases it, and the
remaining runs do not count it. A run that settles after its lease finds its
reservation released, so it counts nothing.

The SQL pair in `backend/migrations/credit_allowance.*.sql` is used by
draft revision `008` after catalogue revision `007`. From the repository root:

```bash
bash tests/backend/integration/run_postgres_allowance.sh
```

The runner builds the backend test image, starts PostgreSQL on a temporary
Docker network and applies the allowance and ledger SQL in isolated test
schemas. It exercises concurrent reservations and credit spending before the
complete Alembic chain is available. The final Alembic round trip remains
part of the application integration.

## Credit ledger and feature integration (FR-56 to FR-60)

Draft revision `009` follows `008`. Each movement has two ledger entries that sum to
zero. A single transaction updates the balances and posts the entries.
PostgreSQL checks the balance of the entries at commit. The treasury funds
rewards and receives successful paid-run charges. User and escrow accounts
cannot overdraw.

- **Community and profiles.** Call `PostgresCredits.reward_upvote`,
  `reward_post`, and `reward_profile` on the same PostgreSQL connection and
  transaction as the authoritative event. Fetch `policy = await credits.settings()`
  before acquiring the transaction connection and pass it to the credit methods.
  Credit writes fail until the caller has started a PostgreSQL transaction.
  With SQLAlchemy, execute a statement through the session before using the
  underlying asyncpg connection so its lazy transaction has started. Credit
  methods use a savepoint and leave commit or rollback to the caller.
  The profile module confirms
  completion. The community module confirms verification and supplies server-
  derived ownership, votes and answer identities. Awards replay by stable
  event key. The implementation awards each voter–answer pair once, including
  when a vote is removed and re-added.
- **Question boosts.** From the authenticated question action, lock the
  community question, verify the actor owns it and its lifecycle allows the
  action, and supply eligible answers from that same transaction. Call
  `boost_question` for a new hold and `settle_question` when an answer is
  accepted or the question closes. Acceptance posts the reward and any boost
  payout together. The notifications adapter uses `boost_payout_amount > 0`
  as evidence of a paid boost and deduplicates by recipient and `event_key`.
  The `amount` column still records the combined payout and acceptance reward.
  A reward-only row has `boost_payout_amount = 0`. A worker should acknowledge
  that row without emitting a `boost.settled` notice. A refund to the asker
  without an eligible answer creates no notification row.
- **CV Adaptor.** Call `CVRunCredits.run` for the authenticated student and
  their request key. It prefers unused monthly allowance. If it raises
  `PaidRunConfirmationRequired`, ask the student to confirm the quoted cost
  and retry with `confirmed_cost`. A failure releases the reservation or
  refunds the hold. A committed request key is single-use. The job runner must
  reconcile reservations left by a process crash from the durable run result.
- **Admin and search.** Construct `PostgresCredits(pool, settings_reader)`
  with the shared WBS-2.2 `SettingsReader` from PR #84. Pass
  `credits.allowance_policy` and `credits.balance` to `PostgresAISearch`.
  WBS-2.2 owns the settings routes and audit trail. Pass the credits service
  to `CVRunCredits` to use the same policy for confirmed extra runs.

The PostgreSQL tests cover quota concurrency, rollover, reward deduplication,
insufficient balance, boost payout and refund, paid-run confirmation and
settlement, and the database constraint that prevents unbalanced entries.
Run them with the command above against a disposable PostgreSQL database.

### Profile-completion reward

Pass `profile_reward_factory(credits, policy_reader_for_session=bind_policy)`
from `app.credits.profile_reward` to the profile runtime. The supplied binder
must read settings through the same SQLAlchemy session that writes the profile,
without opening another session or transaction. In production, bind the admin
settings read query to this session. Use the pool-backed reader for operations
that do not already hold a database connection. Bindings used for profile
reads only construct the adapter.

The profile service determines when a profile qualifies. It saves the update
before calling the adapter, ensuring asyncpg has started the underlying
transaction. The adapter forwards that connection and the current credit policy
to the ledger. The session owns commit and rollback, and the ledger's
`profile:<user_id>` event key makes repeated qualifying edits idempotent.

### Runtime board rewards

With PostgreSQL configured, the running application installs `BoardCreditEvents`
on the existing `BoardService` event port. Question/discussion posts and replies
from verified users earn the configured post reward. An upvote on a question's
reply awards its author at most once per voter/reply pair, including after a
withdrawal and re-addition. Accepting a best answer uses the existing settlement
operation, paying the acceptance reward and any previously held boost together.

All writes and the settings read use the same board database transaction.
A downstream event can be composed through the adapter's `downstream` parameter
(for example the notification writer), rather than replacing the credit adapter.
An error in either handler rolls back both the board change and its reward.
No new migration is needed. Boost purchase/close actions and notification delivery
remain separate integration work. The reward-only settlement outbox entry is not a
paid boost notification.

`test_board_credits_runtime.py` exercises the app routes, current configured
rewards, observable student balance, duplicate-vote protection, balanced ledger
entries and rollback on downstream failure against the migrated PostgreSQL database.
Run with the existing disposable-database test configuration.

### Question boost and closure

The asker of a visible question, when signed in and verified, can read their
private balance and boost options at `GET /credits/questions/{question_id}`.
`POST /credits/questions/{question_id}/boost` accepts a positive integer
`amount` and UUID `request_id`. An identical retry on an open question reuses
the ledger event key; a different amount under that key cannot debit again.
Closed or already-accepted questions reject further boosts.

`POST /credits/questions/{question_id}/close` explicitly closes the question.
Without an accepted answer, the existing settlement service selects a visible,
non-deleted reply by another user by positive upvote count (not net score),
then creation time and stable ID; when none is eligible, it refunds the hold.
Closing again is a no-op. Accepting a best answer also closes the question in
the same board/ledger transaction; closed questions cannot receive new replies
or a new accepted answer. The existing notification handoff handles positive
payouts separately.

The question page offers owner-only boost/close controls with explicit
confirmation, current balance and minimum, and the same request key for an
uncertain purchase retry. The balance and private controls are not exposed to
other users. No migrations are added. Public boost discovery and live
notification delivery remain separate follow-up work. Run
`tests/backend/integration/test_question_boosts_runtime.py` on the disposable
migrated PostgreSQL database before merging.

Active question boosts are visible on the public board as reserved-credit totals.
Question listing orders by active escrow descending, then creation timestamp and stable ID, before pagination; closed or accepted questions no longer receive promotion. No personal wallet balance is exposed.
