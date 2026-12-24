"""No-store and sanitized error containment for Discovery HTTP surfaces."""

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import _unexpected_error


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
        # Uvicorn includes --root-path in scope["path"] behind the demo proxy.
        # Match the same application-relative path as the router.
        root_path = scope.get("root_path", "")
        if root_path and (path == root_path or path.startswith(root_path + "/")):
            path = path[len(root_path) :]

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
