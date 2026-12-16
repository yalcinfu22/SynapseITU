# Authentication source delivery candidate (WBS-1.1)

Source extracted from the previously reviewed runtime stack at 50180d7. Parent is the separate resolver candidate b2afb537, based on dev 662e3b3. No #68 commits, changes to main.py, dependency lock edits or numbered migrations are included. This is a review candidate, not a runnable integrated authentication deployment.

The extracted router factories retain session, registration, password reset and /auth/sessions/me functionality, browser checks and request-scoped adapters. The only adapter import adjustment is to import SQLAlchemy's AsyncSession directly rather than re-export it through the not-yet-merged app.db. No new database implementation. The test image installs the migration dependency group; runtime activation must wait until #68 makes SQLAlchemy/asyncpg runtime dependencies. Existing session SQL stays in drafts; do not run on a shared database.

Review gates: locked CI; compare source against original auth stack; after #68 and shared Database contract review, reattach the original PostgreSQL tests (tests/backend/integration/test_auth_storage.py at 50180d7), agree migration revision/order, verify real outbox writers for registration and recovery, mount with explicit validated configuration and approved cookie/CORS policy. Login-only mounting may be considered separately after session tables exist; no mock writer or default credentials. Account deletion and delivery worker remain disabled. Source extraction does not prove runtime integration.

Refresh-token reuse detection revokes the session family. If a successful refresh response is lost and the client retries the previous refresh token, the session is revoked and the user must sign in again. This is intentional fail-closed behavior.

Review handoff: #131, #132, #153 and #156 have merged into dev. WBS-1.2 verification storage adapters are owned by Ahmed; this candidate supplies the shared auth_tokens schema, including issued_at. Runtime activation and numbered migrations remain separate integration gates.
