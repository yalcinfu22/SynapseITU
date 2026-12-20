# UC-01 manual institutional verification (FR-04 / N-08)

Candidate for review by the WBS-1.2 and WBS-2.2 owners. The normal registration,
email verification and resend paths are unchanged. The existing shared outbox
and append-only admin audit schema are reused; no migration is introduced.

- The initial send plus three failed attempts (or an expired last claim before
  SMTP admission) lead to an exhausted verification intent. Only that terminal
  verification outcome may retain its subject reference as the pending manual
  request; payload, claim and raw token are not retained. Uncertain SMTP
  submissions remain terminal and require explicit resend, not automatic
  replay or manual admission on uncertainty alone.
- The admin page lists requests at `/administration/verification`. Only an
  authenticated active administrator can read or decide. Approval requires
  explicit confirmation of independent institutional identity checking and a
  currently allowed institutional domain. The administrator must obtain
  appropriate independent proof using the team's approved procedure; no
  documents or personal proof are uploaded or stored by this feature.
- The decision rechecks account state and existing exhausted request under
  locks; account verification, institutional assignment, token consumption,
  clearing exhausted references and the append-only audit entry commit
  together. A denial closes current requests without verifying the account.
  A subsequent genuine email verification remains possible. A stale/repeated
  decision returns 409, and user deletion clears the outbox subject through
  the existing foreign key. Normal token verification also closes pending
  manual requests. Requests for suspended or verified accounts are not shown.
- Historical exhausted events before this change have no subject and cannot
  be restored. Users can request a new email.
- Privacy and policy review: pending exhausted rows retain only the existing
  subject foreign key until decision, normal verification or account erasure.
  Agree the pending-request retention procedure and independent proof policy
  with the auth and admin owners before final release; no permissive fallback
  or public submission endpoint is added.

## Verification

Run the existing backend tests in the locked environment; to include the live
database workflow, start a disposable local PostgreSQL instance and run:

```sh
cd backend
SYNAPSEITU_TEST_POSTGRES=1 uv run --locked python -m pytest -c pyproject.toml ../tests/backend/integration/test_account_flow.py
```

The added integration cases inject a confirmed SMTP outage, bring each
scheduled retry forward in the isolated database, and drive actual registration,
student/admin login, authorization, approval or denial, audit, repeat rejection
and session identity against real PostgreSQL. Run the real browser and Mailpit
acceptance separately, including recovery after SMTP comes back and verifying
a normal link after an exhausted attempt. Never use real student data in tests.

This candidate does not claim a complete E01 or E03 release pass.

### Review follow-up and remaining release gates

The PostgreSQL suite now also forces an audit INSERT failure (the entire
decision must roll back and remain retryable), races an ordinary valid link
against manual approval, deletes an account with a pending request through the
actual database foreign key, and checks that denial permits normal resend and
verification after SMTP recovery. The CI backend job explicitly enables these
five scenarios against a disposable pgvector PostgreSQL service.
The deletion assertion tests the database contract, not the as-yet-unmounted
#179 account-erasure HTTP endpoint.

Lock ordering for #174/#179: manual decisions take the administration advisory
lock, active administrator row, then target account row before modifying tokens
and outbox references. Ordinary verification takes the target account row before
token and outbox rows; account erasure must also lock the account before removing
dependent rows. The outbox subject FK uses ON DELETE SET NULL, so a deleted
pending account disappears from the queue. No new personal proof or raw token
retention is introduced. Ahmed and Najib must confirm proof and pending-request
retention policy, including whether a denial should remain non-suspending, before
release.

Prior exact-head evidence: commit `c4a57f0aab02b8d79b842f976aa349f1de6428f2`
passed the dedicated real PostgreSQL step in [CI run 50618319825](https://github.com/yalcinfu22/SynapseITU/actions/runs/50618319825)
(5 passed, 7 deselected, zero skips in the selected cases), and
[security run 50618319798](https://github.com/yalcinfu22/SynapseITU/actions/runs/50618319798)
passed. This evidence applies to that commit; rerun on any new head.

The account page now provides authenticated resend, reports queued delivery
rather than claiming an email has been sent, and handles cooldown. The
expired-link page uses the same authenticated request transport.

The dedicated `Manual verification browser acceptance` workflow drives the
following steps against a disposable database, real backend, real Chromium
frontend and real Mailpit server. SMTP starts unavailable and Mailpit is
started only after the administrator decisions. The test advances only waiting
times on the synthetic rows; the actual delivery worker performs all SMTP
attempts. No mocked browser calls or mail injection are used. Its result is
required on the new head before release.

Browser/real SMTP acceptance protocol:

1. Register and log in as a synthetic student with an allowed institutional
   domain. Use a separately authenticated administrator session.
2. Stop the SMTP service; let the delivery worker exhaust its confirmed failed
   submissions (accelerate retry schedules only in the disposable test database).
3. Confirm the student remains unverified, the request is visible only to an
   active admin, and the approval confirmation explicitly requires independent
   identity checking. Deny one test account and approve another.
4. Reload the student session, verify the approved student's permitted access,
   and check the administrative audit entries and empty queue. Confirm the denied
   account remains unverified.
5. Restore SMTP, request a fresh link as the denied student after cooldown,
   receive the real email in Mailpit, follow the link, and confirm verified
   access. Recheck the queue and audit history.
6. Record the exact head SHA, observed browser results and relevant CI run URL;
   do not treat mocked transport or component tests as this acceptance pass.


### Owner policy proposal (not yet approved)

An administrator should corroborate the claimed institutional identity through
a trusted institution-controlled channel independent of the student's submitted
address (for example, the institutional directory or registrar). Do not request
or retain identity documents in this queue. Record only the existing audited
decision and target reference. Propose expiring unresolved requests after
30 days, clearing their subject reference rather than deleting audit history;
this would require an agreed cleanup implementation and tests. Denial closes
that request only, allowing legitimate later verification via a fresh email;
suspension remains a separate administrator action. Ahmed and Najib must agree
on the retention period, trusted channels and denial semantics before release.
