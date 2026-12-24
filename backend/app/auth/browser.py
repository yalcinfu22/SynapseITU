"""Browser boundary for review-only auth routers. No environment defaults."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import Request, Response

from app.auth.tokens import digest_opaque_token
from app.errors import ApiError

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DNS = re.compile(rf"(?:{_LABEL}\.)+[a-z](?:[a-z0-9-]{{0,61}}[a-z0-9])?")
_LOCAL_UI = "http://localhost:3000"
_LOCAL_API = "http://localhost:8000"
_DEMO_ORIGIN = "http://localhost"
_DEMO_PREFIX = "/backend"


@dataclass(frozen=True)
class CookieTransport:
    origin: str
    local_development: bool = False
    local_demo: bool = False

    def __post_init__(self) -> None:
        if (
            type(self.local_development) is not bool
            or type(self.local_demo) is not bool
            or not isinstance(self.origin, str)
            or (self.local_development and self.local_demo)
        ):
            raise ValueError("Invalid browser transport configuration.")
        if self.local_demo:
            if self.origin != _DEMO_ORIGIN:
                raise ValueError("Demo transport requires the exact loopback proxy origin.")
            return
        if self.local_development:
            if self.origin != _LOCAL_UI:
                raise ValueError("Local browser transport requires the loopback Compose origin.")
            return
        url = urlsplit(self.origin)
        host = url.hostname or ""
        port = url.port
        authority = host if port in (None, 443) else f"{host}:{port}"
        if (
            not _DNS.fullmatch(host)
            or len(host) > 253
            or port == 0
            or self.origin != f"https://{authority}"
        ):
            raise ValueError("Configure a canonical same-origin HTTPS deployment origin.")

    @property
    def cookie_name(self) -> str:
        if self.local_demo:
            return "synapse-demo-refresh"
        return "synapse-local-refresh" if self.local_development else "__Host-synapse-refresh"

    @property
    def cookie_path(self) -> str:
        if self.local_demo:
            return _DEMO_PREFIX + "/auth/sessions"
        return "/auth/sessions" if self.local_development else "/"

    def check_request(self, request: Request) -> None:
        target = urlsplit(_LOCAL_API if self.local_development else self.origin)
        # Rely on the ASGI scheme after trusted proxy processing, never forwarded headers here.
        if (
            request.scope["scheme"] != target.scheme
            or request.headers.getlist("host") != [target.netloc]
            or request.headers.getlist("origin") != [self.origin]
            or request.headers.getlist("x-synapse-request") != ["browser"]
            or request.scope["query_string"]
            or (self.local_demo and request.scope.get("root_path") != _DEMO_PREFIX)
        ):
            raise ApiError(403, "forbidden", "Browser request denied.")

    def optional_refresh_credential(self, request: Request) -> str | None:
        values = []
        for header in request.headers.getlist("cookie"):
            for item in header.split(";"):
                name, separator, value = item.strip().partition("=")
                if name == self.cookie_name and separator:
                    values.append(value)
        if not values:
            return None
        if len(values) == 1:
            try:
                digest_opaque_token(values[0])
            except ValueError:
                pass
            else:
                return values[0]
        raise ApiError(401, "not_authenticated", "Log in to continue.")

    def refresh_credential(self, request: Request) -> str:
        raw = self.optional_refresh_credential(request)
        if raw is None:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        return raw

    def set_refresh(self, response: Response, token: str) -> None:
        response.set_cookie(
            self.cookie_name,
            token,
            path=self.cookie_path,
            secure=not (self.local_development or self.local_demo),
            httponly=True,
            samesite="strict",
        )

    def clear_refresh(self, response: Response) -> None:
        response.delete_cookie(
            self.cookie_name,
            path=self.cookie_path,
            secure=not (self.local_development or self.local_demo),
            httponly=True,
            samesite="strict",
        )
