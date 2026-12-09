"""Independent Discovery ASGI application (WBS-8.3, FR-41, NFR-27).

Run separately from the main SynapseITU backend:

    uvicorn app.discovery.main:app --host 127.0.0.1 --port 8001
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.discovery.api import router
from app.discovery.service import DiscoveryService
from app.errors import (
    _unexpected_error,
    install_error_handlers,
)


class DiscoveryCacheMiddleware:
    """Prevent caching of personalized Discovery responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        if not (path == "/discovery" or path.startswith("/discovery/")):
            await self.app(scope, receive, send)
            return

        async def send_no_store(
            message: Message,
        ) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"

            await send(message)

        await self.app(
            scope,
            receive,
            send_no_store,
        )


async def _discovery_unexpected_error(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Preserve shared error handling and protect HTTP 500 responses."""
    response = await _unexpected_error(
        request,
        exc,
    )

    response.headers["Cache-Control"] = "no-store"

    return response


def create_app(
    discovery_service: DiscoveryService | None = None,
) -> FastAPI:
    """Create an independently configured Discovery application."""
    application = FastAPI(
        title="SynapseITU Discovery API",
        version="0.1.0",
        debug=False,
    )

    install_error_handlers(application)

    # Unexpected exceptions are handled outside ordinary
    # user middleware by Starlette's server-error boundary.
    application.add_exception_handler(
        Exception,
        _discovery_unexpected_error,
    )

    application.add_middleware(DiscoveryCacheMiddleware)

    # No synthetic repositories or authentication are installed
    # in the running application.
    application.state.discovery_service = discovery_service

    @application.get(
        "/health",
        tags=["ops"],
    )
    async def health() -> dict[str, str]:
        """Report process liveness, not integration readiness."""
        return {
            "status": "ok",
            "service": "discovery",
        }

    application.include_router(router)

    return application


app = create_app()
