# Opt-in loopback authentication demo

Set a local `AUTH_SIGNING_KEY` of at least 32 bytes, then run
`docker compose -f compose.yml -f compose.auth-demo.yml up --build`.
Open `http://localhost` (without a port). The overlay builds the frontend for
`http://localhost/backend`, sets `AUTH_LOCAL_DEMO=true`, and passes `/backend`
as the backend's trusted ASGI root path. The proxy strips that prefix before
forwarding and preserves the canonical `Host` and browser `Origin`.

The proxy binds only to `127.0.0.1:80`; direct frontend and backend published
ports are removed by the overlay. The database and Mailpit keep their local
Compose bindings. Do not expose this HTTP mode beyond the loopback host.
Without the overlay, the existing HTTPS cookie transport and local development
configuration remain in effect. Demo refresh cookies are HttpOnly,
SameSite=Strict and scoped to `/backend/auth/sessions`.
