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
