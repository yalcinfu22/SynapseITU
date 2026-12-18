"""Response security headers and pinned Swagger UI assets (WBS-15.3, ZAP baseline findings).

Every response gets ``X-Content-Type-Options: nosniff`` and ``X-Frame-Options: DENY``. The JSON
API gets a Content-Security-Policy that allows nothing and forbids framing. The Swagger page
gets its own policy: its two assets come from one pinned CDN version with Subresource Integrity,
and its one inline script is allowed by hash, so no ``unsafe-inline`` is needed for scripts.
"""

import base64
import hashlib
import re

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SWAGGER_VERSION = "5.36.0"
_CDN = f"https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_VERSION}"
SWAGGER_JS = f"{_CDN}/swagger-ui-bundle.js"
SWAGGER_CSS = f"{_CDN}/swagger-ui.css"
# sha384 of the two files of the pinned version; change them together with SWAGGER_VERSION.
SWAGGER_JS_SRI = "sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"
SWAGGER_CSS_SRI = "sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc"

API_CSP = "default-src 'none'; frame-ancestors 'none'"


def response_security_headers(csp: str = API_CSP) -> dict[str, str]:
    return {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": csp,
    }


FRAME_ONLY_CSP = "frame-ancestors 'none'"  # pages whose third-party assets are not pinned yet


def swagger_page(app: FastAPI, root_path: str) -> tuple[str, str]:
    """The Swagger UI page with integrity attributes, and its Content-Security-Policy."""
    # Same inputs as FastAPI's own /docs page, so root_path, OAuth2 and parameters still apply.
    redirect = app.swagger_ui_oauth2_redirect_url
    html = get_swagger_ui_html(
        openapi_url=root_path + (app.openapi_url or "/openapi.json"),
        title=f"{app.title} - Swagger UI",
        oauth2_redirect_url=root_path + redirect if redirect else None,
        init_oauth=app.swagger_ui_init_oauth,
        swagger_ui_parameters=app.swagger_ui_parameters,
        swagger_js_url=SWAGGER_JS,
        swagger_css_url=SWAGGER_CSS,
        swagger_favicon_url="data:,",
    ).body.decode()
    html = html.replace(
        f'src="{SWAGGER_JS}"',
        f'src="{SWAGGER_JS}" integrity="{SWAGGER_JS_SRI}" crossorigin="anonymous"',
    ).replace(
        f'href="{SWAGGER_CSS}"',
        f'href="{SWAGGER_CSS}" integrity="{SWAGGER_CSS_SRI}" crossorigin="anonymous"',
    )
    inline = re.findall(r"<script>(.*?)</script>", html, re.S)
    if len(inline) != 1 or "integrity=" not in html:
        raise RuntimeError("Unexpected Swagger UI page: cannot compute its policy.")
    digest = base64.b64encode(hashlib.sha256(inline[0].encode()).digest()).decode()
    csp = (
        "default-src 'none'; "
        f"script-src {_CDN}/ 'sha256-{digest}'; "
        f"style-src {_CDN}/; "
        "img-src 'self' data:; connect-src 'self'; font-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    return html, csp


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # /redoc loads unpinned CDN assets: keep it working and only forbid framing.
        csp = FRAME_ONLY_CSP if scope["path"].startswith("/redoc") else API_CSP

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                present = {k.lower() for k, _ in headers}
                for name, value in response_security_headers(csp).items():
                    key = name.lower().encode()
                    if key not in present:
                        headers.append((key, value.encode()))
            await send(message)

        await self.app(scope, receive, send_with_headers)


def install_security_headers(app: FastAPI) -> None:
    """Call after FastAPI(docs_url=None): this serves /docs and its OAuth2 redirect itself."""
    app.add_middleware(SecurityHeadersMiddleware)
    pages: dict[str, tuple[str, str]] = {}

    @app.get("/docs", include_in_schema=False)
    async def swagger_ui(request: Request) -> HTMLResponse:
        root_path = request.scope.get("root_path", "").rstrip("/")
        if root_path not in pages:
            pages[root_path] = swagger_page(app, root_path)
        html, csp = pages[root_path]
        return HTMLResponse(html, headers={"Content-Security-Policy": csp})

    redirect = app.swagger_ui_oauth2_redirect_url
    if redirect:
        page = get_swagger_ui_oauth2_redirect_html().body.decode()
        [inline] = re.findall(r"<script>(.*?)</script>", page, re.S)
        digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
        csp = f"default-src 'none'; script-src 'sha256-{digest}'; frame-ancestors 'none'"

        @app.get(redirect, include_in_schema=False)
        async def swagger_ui_redirect() -> HTMLResponse:
            return HTMLResponse(page, headers={"Content-Security-Policy": csp})
