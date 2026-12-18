# User directory contract for #109

Consumers depend on `UserDirectory.get(user_id: UUID) -> DirectoryUser | None`. A missing UUID
returns `None`. A match returns an immutable `DirectoryUser(id, role, verified, suspended)`. The
flags reflect whether `users.verified_at` and `users.suspended_at` are set. Consumer unit tests can
seed an `InMemoryUserDirectory` with directory records.

Construct `SqlUserDirectory` with the same `Database` instance used by the interest-request
repository. Call `get` from the same task inside the send transaction, after checking caller
authorization, opportunity ownership and recipient input. For owner-initiated sends, require an
existing verified, unsuspended student before inserting a request, returning an existing pending
request, or emitting a send event. Keep the caller authentication and suspension guard. The
interest service owns the public error response.

The SQL lookup uses the caller's session without opening or committing a transaction. It takes
`FOR NO KEY UPDATE` on the recipient before interest-request or outbox writes. Keep the check and
writes in the same transaction so the lock lasts through commit or rollback. A foreign key
enforces existence and takes `FOR KEY SHARE`, which allows concurrent changes to role,
verification or suspension. `FOR NO KEY UPDATE` blocks those changes while still allowing
foreign-key checks. A downstream writer that reacquires the recipient lock must use the same
transaction. If the integration needs to lock multiple user rows, agree a consistent order across
participating writers before activation.
