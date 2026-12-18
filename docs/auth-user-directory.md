# User directory contract for #109

Construct `UserDirectory` with the same `Database` instance used by the interest-request repository.
Call `await directory.lookup(user_id, lock=True)` from the same task, inside the send transaction,
after checking caller authorization, opportunity ownership and the recipient input. The result is
`None` for a missing UUID or a frozen `UserStatus` with `role`, `verified` and `suspended`. The
flags reflect whether `users.verified_at` and `users.suspended_at` are set.

For owner-initiated sends, require an existing verified, unsuspended student before inserting a
request, returning an existing pending request, or emitting a send event. The interest service
owns the public error response. Keep the existing caller authentication and suspension guard.

The lookup uses the caller's session and never opens or commits a transaction. For authorization,
hold the recipient row with `FOR NO KEY UPDATE` before taking interest-request or outbox write
locks and until the caller commits or rolls back. This uses the same mode as the notification
recipient writer and allows foreign-key checks to take `FOR KEY SHARE`. A downstream writer that
reacquires the recipient lock must use the same transaction. If integration needs to lock two
user rows, agree a consistent order across all participating writers before activation.
