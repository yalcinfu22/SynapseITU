# WBS-2.2 moderation backend

This branch stacks on [PR #134](https://github.com/yalcinfu22/SynapseITU/pull/134), which supplies the active-admin guard, request-scoped PostgreSQL store and audit writes. It also inherits the session persistence contract from [PR #133](https://github.com/yalcinfu22/SynapseITU/pull/133). Review the moderation-only diff against #134.

The unmounted router matches #106: `GET /admin/reports`, `GET /admin/reports/{id}` and
`PATCH /admin/reports/{id}/resolution`. List requests use the status and target filters and paired
`after_created_at` / `after_id` cursor. Resolution requires strict confirmation. Queue items
omit the reporter's identity, and details expose only the report context and bounded moderation history.

Resolution uses the shared admin-membership advisory lock, then locks the actor, report, target post
and subject as applicable. It rechecks the current access credential under those locks. Visibility
changes, report closure, suspension and credential revocation where applicable, append-only audit,
and a required notification intent commit or roll back together. Hide and warn fail closed without an
injected `moderation.outcome` writer. The writer must enqueue in the supplied session without
committing or performing delivery. Runtime mounting awaits the reviewed auth/admin migrations and
the moderation-topic outbox handoff. The production queue and worker in #174 need to support the
topic, and the recipient-facing destination needs its own authorization.

The PostgreSQL tests seed disposable databases with the merged board SQL from dev, then apply the
existing auth, admin-audit, and shared-delivery drafts. If the board files are absent on the stacked
base, the fixture reads their exact merged versions from Git. The test writer exercises the outbox
transaction contract without adding a production dependency on #174.

When a post is hidden or removed, other open reports on that post remain in the queue.
Administrators should dismiss those remaining reports after reviewing their context; attempting
another hide on an already hidden or removed post returns `invalid_post_visibility`.
