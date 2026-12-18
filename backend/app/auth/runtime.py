"""How the running application gets its session routes (WBS-1.1; Search Path).

Nothing here is on by default. The deployment gives five settings; with them and a database,
``mount_sessions`` connects the session routes, the token check of every protected route and,
for the local development origin only, the CORS policy.

Registration and password reset are not mounted here: they need the mail outbox writers,
which are not connected yet. No stand-in writer is used (Design Spec, Section 2, R3).
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.auth.api import service_factory, session_router
from app.auth.browser import CookieTransport
from app.auth.lifecycle import DEFAULT_SESSION_POLICY
from app.auth.local_cors import configure_local_cors
from app.auth.tokens import AccessTokenConfig
from app.db import session_factory


@dataclass(frozen=True)
class AuthSettings:
    tokens: AccessTokenConfig
    transport: CookieTransport

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AuthSettings | None":
        """None when ``AUTH_SIGNING_KEY`` is not set: the application then has no login.
        A setting that is missing or not valid raises, so a wrong deployment does not start."""
        env = os.environ if env is None else env
        key = env.get("AUTH_SIGNING_KEY", "")
        if not key:
            return None
        local = env.get("AUTH_LOCAL_DEVELOPMENT", "false")
        if local not in ("true", "false"):
            raise ValueError("AUTH_LOCAL_DEVELOPMENT must be true or false")
        try:
            issuer, audience = env["AUTH_ISSUER"], env["AUTH_AUDIENCE"]
            origin = env["AUTH_BROWSER_ORIGIN"]
        except KeyError as missing:
            raise ValueError(f"{missing.args[0]} is not set") from None
        return cls(
            tokens=AccessTokenConfig(key.encode(), issuer, audience),
            transport=CookieTransport(origin, local == "true"),
        )


def mount_sessions(app: FastAPI, engine: AsyncEngine, settings: AuthSettings) -> None:
    """Login, refresh, logout and ``/auth/sessions/me``, with the settings of the deployment."""
    app.state.auth_service_factory = service_factory(
        session_factory(engine), settings.tokens, DEFAULT_SESSION_POLICY
    )
    app.include_router(session_router(settings.transport))
    # A no-op outside local development: HTTPS deployments are same-origin.
    configure_local_cors(app, settings.transport)
