# User management and admin audit

WBS-2.2 implements the FR-10 and UC-22 service operations. The shared Admin authorization check uses the accepted CurrentUser contract. The future HTTP entry point must obtain the actor through get_current_user. Request data can select the target and action but cannot set the actor or audit identity.

## Listing and confirmed writes

- The admin view projects user ID, name, email, role, and verification and suspension flags. Name and email distinguish accounts with the same name. Search is a case-insensitive literal substring of name or email. The adapter must bind search values and escape SQL wildcard characters.
- Apply role, verification and suspension filters together. Order by UUID, return at most the requested limit (default 50, maximum 100), and use the final ID as the next cursor. The flags reflect whether verified_at and suspended_at are present.
- Require an explicit confirmation for a role change, suspension or reactivation. Cancellation and no-op changes leave account and audit state unchanged. Agree on binding UI confirmation to the displayed account revision when designing the HTTP contract.
- The repository rechecks the actor and target access state, applies only the role or suspension change, and appends one audit row in the same transaction. A stale target returns a conflict. A known rollback leaves both records unchanged. The audit includes administrator UUID, action, target type, target UUID and UTC time. Read filters, audit details and retention remain part of the FR-13 viewer and schema review.

## Proposed safeguards and integration

- Keep self-demotion and self-suspension blocked. An active Admin can manage another Admin, subject to a transactionally enforced minimum of one active Admin. Admin promotion remains outside this service until the team reviews provisioning. Test concurrent cross-suspension and demotion against PostgreSQL once the adapter exists.
- Agree on role changes with the profile, opportunities and applications owners. Existing records are neither deleted nor transferred by this service. Review what each role may still see or manage when it owns records from an earlier role.
- For subsequent login, refresh and protected requests, authentication must load authoritative account status and role before granting access. A token issued before the change must not preserve earlier privileges. Decide session invalidation, reactivation and in-flight request behavior with the auth and architecture owners. Updating suspended_at does not revoke tokens or create session records.
- This unit exercises the service and a test fake. PostgreSQL atomicity, audit retention and authentication enforcement for pre-existing sessions need integration tests.
