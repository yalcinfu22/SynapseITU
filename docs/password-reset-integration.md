# Password reset integration (WBS-1.1, #76)

This candidate reuses PasswordRecovery, CookieTransport, auth_tokens, the existing bilingual
recovery page and the shared SMTP adapter. It does not change the registration/verification
queue or mount account deletion.

## Deployment

1. Coordinate the named password_reset_jobs revision with #174 (planned 011) and the draft
   #181 integration. The current dev head is 009; the merge order must preserve one Alembic
   head. Do not merge two migrations that both follow 009.
2. Apply the reviewed migration on a disposable database first. Configure a dedicated secret
   AUTH_RESET_DELIVERY_KEY (at least 32 bytes, not the signing key) using deployment secrets.
   For example, generate it with Python secrets.token_urlsafe(48). Keep it stable across
   restarts while pending jobs exist. Never commit or print the real value.
3. Existing auth and SMTP settings must be present. Recovery is not mounted if the delivery
   key or mailer is missing. Use the existing HTTPS same-origin or supported local mode.
4. Test with a synthetic account and Mailpit. Request reset, open the fragment link, submit a
   new password, verify old credentials are rejected, and confirm the link cannot be reused.
   The backend integration test uses a mailer double; real browser and SMTP acceptance are
   separate. Run it against a disposable PostgreSQL database:
   `cd backend; SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest -c pyproject.toml ../tests/backend/integration/test_password_reset_flow.py`.

## Delivery and safety

Requests for unknown addresses enqueue the same nonce-only job and return the same 202 as a
known address. No address or raw token is stored in the queue. The token and intent commit
together; the separate key reconstructs the same credential on retries. Only active token
recipients receive email. A claim has a bounded lease and a fence; SMTP runs outside database
transactions. An uncertain acknowledgement can cause duplicate delivery of the same link,
not a new credential. Four attempts, 30-second retry delay, and the original 30-minute token
expiry bound delivery. Expired/exhausted queue rows are removed; a fresh reset can be requested.
A fragment avoids the token in initial HTTP requests. Existing security and password policy
remain unchanged. The password change and revocation use the existing atomic transaction.

A reset does not grant access to a suspended or deleted user. Monitor queue failures without
logging addresses, nonces, tokens or SMTP payloads. Deployment-level abuse controls and actual
SMTP/browser acceptance need review before release. No changes to teammates' branches.

AI assistance: ChatGPT drafted the integration and tests; review and test results must be
recorded independently. The candidate is not release acceptance until required CI, database
and browser tests, and team review succeed.
