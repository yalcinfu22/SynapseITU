# D4 owner follow-ups

## Current owner status - December 24, 2026

This section supersedes the historical draft messages and
blocker table below. Historical messages are retained for
traceability; they are not new requests sent to owners.

| Owner / area | Current status |
|---|---|
| Ahmedsaid3 - #119 | Resolved by #146; focused privacy regression passed |
| Yusuf - CV worker | Path-sensitive assertion still present at lines 190-196 of test_cv_pdf_worker.py; test reliability follow-up remains |
| Amr and Najib - credit erasure | #179 remains inactive pending owner-approved retention/anonymization policy for immutable identifying reward history |
| Najib - mounted authorization | Default inventory corrected and configured-runtime structural coverage added; focused regression and representative PostgreSQL integration passed |
| Module owners and QA | Broader cross-module behavioral coverage and deployment acceptance remain separate tasks |

The CV worker assertion includes the interpreter path when
checking for the synthetic PDF marker. This is a historical
false-positive test finding, not evidence of a secret leak.
The CV worker test has not been modified or rerun in this update.

Account erasure must not be activated solely on the basis of
these security tests. Retention, storage reconciliation and
physical-erasure obligations remain separate owner decisions.

The historical #68/#94 and missing-runtime blockers below
must not be interpreted as current blanket blockers.

Drafts only; nothing has been sent. Evidence: `docs/security/endpoint-authorization-matrix.md` on `najib/security-authz-evidence`.

## Ahmedsaid3 (#119, shared LLM gateway)

Resolved by #146 (merged December 13). The seven former strict xfails are now ordinary regression tests; historical reproduction follows.

> #119 is confirmed against `backend/app/ai/llm.py`. On a failed validation `_attempts` (lines 118-124) appends the model's raw reply to the next request, and `_short()` (lines 133-139) copies the error location and message into the retry feedback and into `AIResponseError`. Dict keys from the reply and custom validator messages can therefore carry CV-derived text. The evidence branch has `tests/backend/unit/test_ai_retry_privacy.py` with 7 strict xfail tests (value, unknown key, three retries, validation location, custom message, in feedback and in the final error) and 3 passing guards (feedback for a wrong-type value, error text after all retries, usage log). They accept only an AssertionError. When you fix the gateway they turn into XPASS; remove the markers then. I have not changed the gateway.

## Yusuf (#114 CV, #117 ranking)

Actionable now (test only), the rest blocked.

> `test_worker_does_not_inherit_application_secrets` fails when the Python interpreter path contains "Python" (reproduced with the locked dependencies in a directory named PythonVenv), because `b"Python" not in json.dumps(args)` also sees `sys.executable`. A stricter version that passes in that case: assert `args[0][1:] == ["-E", "-B", "-m", "app.profiles.cv_pdf_worker"]`, keep the env checks, and check the remaining argv for the marker (see matrix section 5). The secret-isolation checks are unchanged.
>
> Coordination only for #119: the CV summary uses the shared gateway, so it is historically affected before #146 landed. Runtime checks for `/profiles/me/cv*` (cross-user, suspended, deleted account) wait for #114 to be mounted with an authentication source.

## Amr (credits #115, #127, #88)

Actionable now (design decision), reproduction blocked.

> Predicted, not reproduced: in `credit_ledger.up.sql` the columns `credit_question_boosts.asker_id` (line 34), `credit_cv_runs.user_id` (42) and `credit_notification_outbox.recipient_id` (58) reference `users(id)` without `ON DELETE`. Account deletion deletes the user row in one transaction and has no default planner, so unless a credits step in `prepare` removes or anonymises those rows first, the delete fails and the user sees 503. Please decide the retention rule for these rows (the team has not set one) and either add the `prepare` step or the `ON DELETE` behaviour. `credit_accounts` (SET NULL) and `ai_monthly_usage` (CASCADE) are already defined.

## Summary (historical; see the current status above)

| Work | Who | State |
|---|---|---|
| Stop resending raw replies and error locations (#119) | Ahmedsaid3 | resolved by #146 |
| Loosen the #114 worker test | Yusuf | actionable (test only) |
| Credit erasure rule and `prepare` step | Amr | actionable (needs a retention decision) |
| Extend mounted-route authorization tests per merged router | Najib | after the auth seam and each router are mounted |
| PostgreSQL owner-state checks | - | blocked by #68 |
| AI-search end to end | - | blocked by #94 |
| Cross-user checks for applications, boards, CV, credits, notifications | - | blocked by runtime wiring, migrations 003-010 |
| F3a reproduction, erasure end to end | - | blocked by unmounted deletion, composed credits, PostgreSQL |
