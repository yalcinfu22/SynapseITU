"""Independent Discovery ASGI application (WBS-8.3, FR-41, NFR-27).

Run separately from the main SynapseITU backend:

    uvicorn app.discovery.main:app --host 127.0.0.1 --port 8001
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.discovery.api import router
from app.discovery.runtime import DiscoveryRuntimeConfig, open_discovery_runtime
from app.discovery.service import DiscoveryService
from app.errors import (
    _unexpected_error,
    install_error_handlers,
)


class DiscoveryCacheMiddleware:
    """Protect Discovery responses and contain unexpected exceptions."""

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

        response_started = False

        async def send_no_store(
            message: Message,
        ) -> None:
            nonlocal response_started

            if message["type"] == "http.response.start":
                response_started = True

                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"

            await send(message)

        try:
            await self.app(
                scope,
                receive,
                send_no_store,
            )
        except Exception as exc:
            if not response_started:
                # Reuse the shared sanitized error response.
                # Do not propagate the original exception to
                # the outer ASGI server.
                response = await _discovery_unexpected_error(
                    Request(scope, receive=receive),
                    exc,
                )

                await response(
                    scope,
                    receive,
                    send_no_store,
                )

                return
        else:
            return

        # HTTP headers have already been sent. A second
        # response would violate the ASGI protocol.
        # Raise a generic error outside the exception handler
        # rather than propagating the original exception.
        raise RuntimeError("Discovery response failed after it started.")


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
    *,
    runtime_config: DiscoveryRuntimeConfig | None = None,
) -> FastAPI:
    """Create an independently configured Discovery application."""
    if discovery_service is not None and runtime_config is not None:
        raise ValueError("Choose injected or configured Discovery service, not both.")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if runtime_config is None:
            yield
        else:
            async with open_discovery_runtime(app, runtime_config):
                yield

    application = FastAPI(
        lifespan=lifespan,
        title="SynapseITU Discovery API",
        version="0.1.0",
        debug=False,
    )

    install_error_handlers(application)

    # Preserve the shared error contract for failures outside
    # the Discovery-specific middleware boundary.
    application.add_exception_handler(
        Exception,
        _discovery_unexpected_error,
    )

    application.add_middleware(DiscoveryCacheMiddleware)

    # Production integrations must be explicitly configured.
    # No synthetic authentication or repositories are installed.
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


app = create_app(runtime_config=DiscoveryRuntimeConfig.from_env())
