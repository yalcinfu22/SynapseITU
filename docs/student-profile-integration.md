# Student profile and application integration candidate

Stacked on the student journey draft (#181). Integrates the reviewed candidate
work from #114, #172, #115 and #127, with the admin-settings schema from #134.
This is a development/review branch; owners must agree on the final migration
order before any overlapping PRs merge.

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
   fill education and skills, and save. Use an open opportunity with matching
   requirements. Apply and inspect the application history. A qualifying profile
   gets the configured reward once. The verified student can upload/delete a
   synthetic PDF; no external CV generation is enabled by this branch.

## Review boundaries

- All profile/CV requests are bearer-authenticated through the existing browser
  session, no cookie-only fallback. Multipart POST and DELETE are limited to
  the current user's CV endpoint; no mutation is replayed.
- Profile completion uses the same database transaction for the real reward
  ledger, and eligibility/application reads see the committed profile.
- The chain follows 010 -> auth_sessions -> verification_jobs -> 008 -> 009 -> hidden_opportunities -> 011 -> 012 -> admin_settings ->
  cv_profiles -> cv_summary_jobs. Coordinate final revision names/ordering.
- Credit allowance options are wired to real storage, while AI runs, board
  rewards, notifications, password recovery and account erasure still need
  dedicated integration. CV summary generation remains disabled until the
  authorized local-only model and policy switches are connected.
- The tests include a disposable PostgreSQL profile-to-application and reward
  idempotency test, and bearer CV transport test. Runtime verification is
  required before merge.
