# Opt-in loopback authentication demo

## Automated fresh demo setup

Requirements: Python 3.10+, Docker and Docker Compose v2.

From the repository root, run:

    python3 scripts/setup_auth_demo.py --start

For Windows users running Docker inside WSL:

    python scripts/setup_auth_demo.py --start --wsl-distro DISTRO_NAME

Replace DISTRO_NAME with your WSL distribution name.

The script generates independent authentication signing and password
reset delivery keys, validates Compose configuration, starts PostgreSQL,
applies migrations and starts the demo services, including the notification
worker. The demo overlay enables moderation and notification delivery for the
backend and enables delivery for the worker. Existing `.env` values and keys
are preserved. These features remain disabled in the base Compose setup.

Application: http://localhost
Mailpit (default port): http://localhost:8025

To prepare configuration without starting containers:

    python3 scripts/setup_auth_demo.py --prepare

Existing valid keys are preserved. Never commit or share .env.

Automated startup is intended for fresh local deployments only.
It refuses existing Compose projects and detected conflicting Docker
resources. It never automatically deletes containers or volumes.

If the default project (synapseitu) already exists, choose an unused
project name:

    python3 scripts/setup_auth_demo.py --start --project synapseitu-demo

For WSL, also include --wsl-distro DISTRO_NAME.
A different project name does not resolve occupied ports. The required
ports must still be available.

If startup fails, inspect the reported stage before attempting recovery.

Institutional domain configuration and administrator provisioning
remain separate setup steps.

Run regression tests with:

    python3 -m unittest discover -s scripts -p test_setup_auth_demo.py -v

### Safety limitations

The --check option performs preliminary project and default Docker
port checks. The --start option checks resolved published ports.

Non-Docker port conflicts may only be detected during startup.
Do not run concurrent setup attempts against the same Docker daemon.

A failed startup may leave newly created resources in place.
The script does not automatically remove them.

Existing environment files should use simple dotenv assignments.
Complex multiline configurations are not supported reliably.

## Manual setup

Set a local `AUTH_SIGNING_KEY` of at least 32 bytes, then run
`docker compose -f compose.yml -f compose.auth-demo.yml --profile notifications up --build`.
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
