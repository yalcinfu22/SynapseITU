# Administration frontend integration

This frontend-only review follows the authentication frontend. The administration persistence and unmounted API were preserved in `3d9d580`. The settings range display uses the reviewed hyphen correction.

## Pages and contracts

UI pages use /administration, /administration/users, /administration/moderation, /administration/settings and /administration/audit. The distinct UI prefix avoids collisions with same-origin backend /admin/users and /admin/settings paths. Administrator login uses /administration as its home. Owners retain the existing temporary /account destination. No shared shell or design token definitions were changed.

| Requirement | Interface and behavior |
| --- | --- |
| FR-10 | GET /admin/users with search, role, verified, suspended, limit and ascending UUID after cursor. Search covers name/email. Explicit confirmation precedes role and suspension PATCH operations. No administrator-grant control is offered; self-demotion and self-suspension controls are disabled. Backend last-admin, stale-state and transaction protections remain authoritative. |
| FR-12, FR-13 | Read-only GET /admin/audit-events and /admin/audit-events/{id}. Filters use action, admin_id, target_ref, since and until; chronological pagination passes the last row's UUID as before. Local date inputs become timezone-aware ISO instants. The UI displays a meaningful action, localized time and target reference when details are opened. It does not render arbitrary details or raw errors. |
| FR-14 | GET /admin/settings and PATCH /admin/settings/{key}. Seven numeric fields enforce 0 through 2,147,483,647, with minimum_question_boost requiring at least 1. Boolean switches use only ai_search, cv_adaptor, cv_summary, discovery, candidate_ranking and chatbot. Unknown future keys are hidden pending review. |
| Moderation | `/administration/moderation` uses `GET /admin/reports` with `limit` (20), `status` (open, resolved or dismissed, default open), optional `target` (post or user) and both cursor fields `after_id` and `after_created_at`, taken together from the last row shown. `GET /admin/reports/{id}` supplies the reason, post context and author history. Applicable actions are hide (visible post), remove (post not already removed), warn and suspend (a known subject; suspend is not offered for the administrator's own account) and dismiss (always while open). The browser does not decide authorization: the backend answers any disallowed action with 409 and the page shows the mapped message. `PATCH /admin/reports/{id}/resolution` sends `{action, confirmed: true}` only after an explicit confirmation dialog. Closed reports are read-only. A report whose target was retained without an account or post offers only dismissal. Reports, reasons, post bodies and titles are rendered as plain text. |
| NFR-03 | AdminShell hides children while identity restores and denies anonymous, student, owner or suspended identities. Account invalidation unmounts all protected page state. Every endpoint still uses backend authorization. |
| NFR-16 | Administration resources have English and Turkish versions, switched at runtime in the administration shell. The selected language scopes lang and timestamp formatting. Shared authentication and application language resources still require WBS-14.4 integration. |

Users use a page size of 20 with the server's last UUID as the cursor. Audit uses the actual before cursor. Next-page requests preserve the applied filters, and filters reset the cursor. Because the API returns items without a total/has-more flag, a full page enables Next; a subsequent empty page is a valid terminal page. First-page controls reload without a cursor.

Moderation filters stay applied while paging because the cursor is added to the applied query, not to unapplied form values; applying filters or returning to the first page drops the cursor. After any resolution attempt, whether it succeeds, conflicts (`report_closed`, `report_target_unavailable`, a changed target or another 409) or ends uncertain (a lost response, a timeout or 503), the page sends the mutation exactly once and never replays it. It then reloads the report and the queue, and it offers no action until the report has loaded again. If that reload fails, only a manual reload is offered. Backend routes, authorization and retention policy are unchanged; the moderation runtime still depends on the boards and reports tables from the 003/004 migrations.

## Authenticated operations and uncertainty

AuthProvider exposes read and patch operations backed by its one BrowserSession. The shared Web Lock serializes reads, refresh, login, logout and administrative writes. Before a PATCH, rotate once to obtain the latest access_jti, verify the unchanged pinned session and marker, then send exactly one mutation. Neither a denied response nor a timeout causes automatic replay. Responses are fenced again before returning to the UI.

Every auth request, protected read and administrative mutation receives a 15-second AbortSignal timeout. This bounds network occupancy of the shared lock; one read recovery or refresh-plus-write can involve two bounded requests. Waiting requests still respect lock order. An uncertain update advises reloading current data before an explicit resubmission. User-change attempts reload the list after completion or error. Settings offer an explicit current-value reload. Neither flow claims a timeout proves rollback.

## Validation and remaining dependencies

Unit/component tests mock the AuthProvider operations for UI behavior. Shared transport tests use a stateful double that replaces the accepted JTI on every refresh. They cover pre-write rotation, single submission on 401/409/503, and timeout releasing the lock for logout. The production browser harness uses the same single-JTI model and an admin authorization check, with synthetic users, settings and audit events.

With the separate browser harness applied, to reproduce production screenshots, build with NEXT_PUBLIC_API_BASE_URL=https://synapse.example:3443 and NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT=false. Run the generated standalone server on loopback port 3001 with its generated static assets, and tests/frontend/auth-https.cjs with temporary certificate paths on port 3443. Run tests/frontend/admin-browser.cjs with SYNAPSEITU_PLAYWRIGHT pointing to an existing Playwright module and SYNAPSEITU_EVIDENCE outside the repository. Chromium's self-signed certificate exception is limited to this test context. The harness intercepts auth/admin requests; it does not contact PostgreSQL, mail or AI services.

Production requires reviewed migration placement, authentication configuration and approved API mounting. The earlier PostgreSQL automatic approval rejection remains in effect; no bypass or new real-database test was attempted. FR-11 moderation, institutional verification, import status, AI usage aggregation and proof of FR-15 provider-call prevention remain separate integrations. The knowledge_search switch remains a documented coordination proposal until its consumer is integrated.

## AI usage (WBS-16.5)

OpenAI Codex gpt-6.1-sol prepared the frontend, transport extension, tests and documentation. Initial timeout testing exposed a missing logout response in the stateful double; it was corrected. Source review moved frontend pages to /administration to avoid collisions with backend API paths. Tests were added alongside implementation; no test-first claim is made. Human review time and token counts are not recorded. Teammate approval, CI and production acceptance remain pending.

## A3 lifecycle correction

Moderation detail reloads and queue refreshes are fenced by component layout-effect cleanup and the originating authentication generation. The admin shell is keyed by identity and generation. User and settings continuations use the same guard; no mutation is replayed. Normal authorized moderation reloads are preserved. Component regressions cover settled mutations after logout or replacement; real runtime integration and reviewer re-review remain pending.
