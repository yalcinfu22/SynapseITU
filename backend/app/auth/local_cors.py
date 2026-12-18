"""Restricted local browser CORS extracted from the existing runtime candidate."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.browser import CookieTransport


def configure_local_cors(app: FastAPI, transport: CookieTransport) -> None:
    """Opt in only for the validated loopback UI; HTTPS stays same-origin.

    CORS does not replace CookieTransport's Host, Origin and CSRF checks.
    """
    if transport.local_development:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[transport.origin],
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Synapse-Request",
                "X-Synapse-Session",
            ],
            max_age=600,
        )
