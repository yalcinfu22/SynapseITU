# WBS-2.2 moderation backend

This PR targets `dev` and uses the authentication and administration schemas already in
its Alembic chain. The reports router is independent of #200's users, settings and audit
routes. Set `SYNAPSEITU_MODERATION=enabled` after applying the migrations and configuring
authentication and PostgreSQL. Startup checks the shared delivery schema before starting
the moderation worker. The setting defaults to disabled.

The router supplies the existing #106 contract for the report queue, report details and
confirmed resolution. Queue items omit the reporter's identity. Details require active
administrator access and expose bounded context and moderation history.

Resolution takes the shared admin membership lock, locks the actor, report, post and
subject as applicable, and rechecks the live credential. Report closure, visibility,
suspension and credential revocation where applicable, audit, and notification enqueue
commit in the same transaction. Hide and warn fail closed without the writer.

The producer and worker use the shared outbox from #174, already present in `dev` as
revision `011`. The worker handles only `moderation.outcome` and uses the shared claim
fence and inbox delivery logic. The notice goes to the affected user through the existing
recipient-only inbox, with no link to the administrator report details.

After a post is hidden or removed, other open reports on the same post remain in the
queue. Administrators can review and dismiss those reports. Attempting another hide on
an already hidden or removed post returns `invalid_post_visibility`.
