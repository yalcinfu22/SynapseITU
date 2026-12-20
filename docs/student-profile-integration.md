# Student profile and application integration

Integrated into dev through [#181](https://github.com/yalcinfu22/SynapseITU/pull/181)
and [#182](https://github.com/yalcinfu22/SynapseITU/pull/182), incorporating the
profile work from #114 and credit/transaction work from #172, #115 and #127,
with the admin-settings schema from #134. #114 was closed as superseded; do
not merge its old runtime over the integrated feature.

As of 2026-12-19, authenticated profile editing, private CV lifecycle,
transactional reward and application eligibility have assembled synthetic-data
acceptance evidence. See [Profile delivery status](profile-management.md)
and [issue #113](https://github.com/yalcinfu22/SynapseITU/issues/113#issuecomment-7866269134).
The remaining release gates and privacy defaults still apply.

## Local demo (Linux, disposable synthetic data only)

1. Copy the root .env.example to .env if not already present. Set a random
   AUTH_SIGNING_KEY and use the documented localhost origin. Use the existing
   database/Mailpit setup; run `docker compose up -d --wait db mailpit` and
   `docker compose run --rm --build migrate upgrade head`.
2. Provision an empty private directory outside the repository with restrictive
   permissions. The backend container uses UID 1001. For example, pick an
   absolute path, create it with mode 0700, generate a nonzero UUID, write the
   exact UUID plus newline to .cv-storage-id, and set ownership of both to
   UID 1001. The marker must be a regular file, not a symlink. Do not change or
   remove the identity for an existing storage directory.
3. Add SYNAPSEITU_PRIVATE_CV_HOST_ROOT (absolute host directory) and
   SYNAPSEITU_PRIVATE_CV_STORAGE_ID (matching UUID) to .env. Keep that directory
   private; do not mount it into Next.js or add it to Git.
4. Run `docker compose -f compose.yml -f compose.profile-demo.yml up --build backend`.
   The profile runtime stays disabled on the ordinary Compose setup.
5. The current production frontend deliberately refuses the cross-origin local
   auth exception. Use the local development frontend on the host:
   `cd frontend && npm ci && NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT=true NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 npm run dev`.
   Open http://localhost:3000 and Mailpit at http://localhost:8025.
6. Register and verify a synthetic institutional student, sign in, open Profile,
   fill education, skills and at least two other sections, and save. Use an
   open opportunity with matching requirements. Apply and inspect the
   application history. A qualifying profile gets the configured reward once.
   The verified student can upload, replace and delete a synthetic PDF;
   summary generation remains disabled by default.

## Review boundaries

- All profile/CV requests are bearer-authenticated through the existing browser
  session, no cookie-only fallback. Multipart POST and DELETE are limited to
  the current user's CV endpoint; no mutation is replayed.
- Profile completion uses the same database transaction for the real reward
  ledger, and eligibility/application reads see the committed profile.
- On dev the registered chain follows `010` -> `auth_sessions` ->
  `verification_jobs` -> `008` -> `009` -> `hidden_opportunities` ->
  `011` -> `012` -> `admin_settings` -> `cv_profiles` ->
  `cv_summary_jobs` -> `password_reset_jobs` (dev inspected 2026-12-20).
  The one-head regression is
  [test_migration_chain.py](../tests/backend/unit/test_migration_chain.py).
  Coordinate any later account-erasure or CV Adaptor migrations with their
  owners; do not apply unnumbered drafts manually.
- Credit allowance options and the real profile reward are wired to storage.
  The selected local-only CV Summary runtime #205 is merged; #190 is
  closed as superseded. Generation remains disabled by default, and #64/#225
  require final consent/recipient and synthetic-data acceptance. See
  [the local CV Summary guide](profile-management.md#independent-local-cv-summary-activation-wbs-42).
  Account-level erasure remains #76/#179. CV Adaptor is tracked separately
  in #120/#189.
- The tests include a disposable PostgreSQL profile-to-application and reward
  idempotency test and bearer CV transport tests. The earlier contributor
  acceptance covers the authenticated profile/CV flow, but final integrated
  release-candidate PostgreSQL, browser and security/privacy verification
  remains required.
