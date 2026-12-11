# Runtime composition (WBS-1.1, 2.2, 12.1)

`app/runtime.py` mounts the authentication, administration and notification routers on the existing application. It is off unless `SYNAPSEITU_RUNTIME=enabled`. An enabled but incomplete or invalid profile raises when the application is built, and no database engine is opened first.

Configuration: `DATABASE_URL`, `SYNAPSEITU_ACCESS_KEY` and `SYNAPSEITU_RECOVERY_KEY` (independent 64-character hex keys), `SYNAPSEITU_TOKEN_ISSUER`, `SYNAPSEITU_TOKEN_AUDIENCE`, `SYNAPSEITU_PUBLIC_ORIGIN` (canonical https origin) and optionally `SYNAPSEITU_LOCAL_DEVELOPMENT=1` (loopback Compose origin only).

Mounted: sessions, registrations, password resets, admin settings, users, moderation and audit (the real outbox notification writer is passed to moderation), notifications, and the stored AI-search switch (`SettingsReader` over `SessionSettings`, read on every request). All modules share one engine and session factory, and the engine is disposed on shutdown even if the application raises.

Not mounted or started: account deletion, the delivery worker, deadline scanning, paid boosts, file erasure, manual verification, AI usage and import-status admin routes. No AI-search service is composed, so an enabled switch answers 503 `not_configured` until its owners supply one. No synthetic users or browser-fixture credentials exist in this profile.

## Local browser development

With `SYNAPSEITU_LOCAL_DEVELOPMENT=1` the runtime also adds CORS for the Next.js dev server and nothing else. Set `SYNAPSEITU_PUBLIC_ORIGIN=http://localhost:3000` (the only value accepted in this mode), run the API on `http://localhost:8000`, and set `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` and `NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT=true` for the frontend. Use throwaway local values for `DATABASE_URL` and the two hex keys; never reuse deployed ones.

Allowed: origin `http://localhost:3000` only, credentials, methods GET/POST/PUT/PATCH/DELETE, headers `Authorization`, `Content-Type`, `X-Synapse-Request` and `X-Synapse-Session`. Any other origin fails the preflight (400) and receives no CORS headers. CORS does not weaken `CookieTransport`: scheme, Host, Origin and the CSRF marker are still checked on every browser credential request. Outside local development there is no CORS and the deployment must be same-origin HTTPS.
