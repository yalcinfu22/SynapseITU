"""Opt-in O12 local gateway; no arbitrary destinations or delegated identity headers."""

import asyncio
import json
import os
from collections.abc import Mapping
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, Request

from app.auth.current_user import CurrentUser, bearer_token
from app.discovery.api import require_verified_student
from app.discovery.models import DEFAULT_LIMIT, DiscoveryAvailability, DiscoveryIn, DiscoveryOut
from app.errors import ApiError, error_responses

DiscoveryOperation = Literal["availability", "search", "interests"]
LOCAL_DISCOVERY_URL = "http://127.0.0.1:8001"
COMPOSE_DISCOVERY_URL = "http://discovery:8001"
MAX_RESPONSE_BYTES = 256 * 1024
GATEWAY_TIMEOUT_S = 25.0

# Forward only known status/code combinations, never upstream message or fields.
_SAFE_ERRORS = {
    (401, "not_authenticated"),
    (403, "forbidden"),
    (403, "not_verified"),
    (403, "account_suspended"),
    (409, "browser_session_changed"),
    (503, "not_configured"),
    (503, "discovery_processing_unavailable"),
    (503, "discovery_capacity"),
    (503, "discovery_unavailable"),
    (503, "unsafe_search_text"),
}


def _unavailable() -> ApiError:
    return ApiError(503, "discovery_unavailable", "Discovery is temporarily unavailable.")


class DiscoveryGateway:
    """Forward one validated bearer request to the independent local service.

    An injected HTTP transport is only supported for deterministic tests.
    """

    def __init__(
        self, *, compose: bool = False, transport: httpx.MockTransport | None = None
    ) -> None:
        if transport is not None and type(transport) is not httpx.MockTransport:
            raise ValueError("Invalid Discovery gateway test transport.")
        self._transport = transport
        self._compose = compose

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "DiscoveryGateway | None":
        config = os.environ if env is None else env
        enabled = config.get("SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED", "0")
        if enabled == "0":
            return None
        if enabled != "1":
            raise ValueError("SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED must be 0 or 1.")
        route = config.get("SYNAPSEITU_DISCOVERY_ROUTE", "loopback")
        if route not in ("loopback", "compose"):
            raise ValueError("SYNAPSEITU_DISCOVERY_ROUTE must be loopback or compose.")
        return cls(compose=route == "compose")

    async def forward(
        self, operation: DiscoveryOperation, token: str, body: DiscoveryIn | None = None
    ) -> DiscoveryAvailability | DiscoveryOut:
        if operation not in ("availability", "search", "interests"):
            raise _unavailable()
        url = COMPOSE_DISCOVERY_URL if self._compose else LOCAL_DISCOVERY_URL
        try:
            async with (
                asyncio.timeout(GATEWAY_TIMEOUT_S),
                httpx.AsyncClient(
                    transport=self._transport,
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(GATEWAY_TIMEOUT_S, connect=2.0),
                ) as client,
                client.stream(
                    "POST",
                    f"{url}/discovery/{operation}",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                        "Cache-Control": "no-store",
                    },
                    **({"json": body.model_dump()} if body is not None else {}),
                ) as response,
            ):
                if (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                    != "application/json"
                    or response.headers.get("content-encoding", "identity").lower() != "identity"
                ):
                    raise _unavailable()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise _unavailable()
                    data.extend(chunk)
                status = response.status_code
            value = json.loads(data)
            if status != 200:
                error = value.get("error") if isinstance(value, dict) else None
                code = error.get("code") if isinstance(error, dict) else None
                if isinstance(code, str) and (status, code) in _SAFE_ERRORS:
                    raise ApiError(status, code, "Discovery request could not be completed.")
                raise _unavailable()
            if operation == "availability":
                return DiscoveryAvailability.model_validate_json(data)
            # A computed link is not accepted as a model input. Recompute it,
            # rejecting wrong links and unexpected fields rather than reflecting them.
            maximum = body.limit if operation == "search" and body is not None else DEFAULT_LIMIT
            if not isinstance(value["items"], list) or len(value["items"]) > maximum:
                raise _unavailable()
            for item in value["items"]:
                if item.pop("link") != f"/opportunities/{item['opportunity_id']}":
                    raise _unavailable()
            return DiscoveryOut.model_validate_json(json.dumps(value))
        except ApiError:
            raise
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, AttributeError):
            raise _unavailable() from None


def create_discovery_gateway_router(gateway: DiscoveryGateway) -> APIRouter:
    router = APIRouter(prefix="/discovery", tags=["discovery-gateway"])
    student = Annotated[CurrentUser, Depends(require_verified_student)]
    errors = error_responses(401, 403, 409, 422, 500, 503)

    def credential(request: Request) -> str:
        token = bearer_token(request)
        if token is None:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        return token

    @router.post("/availability", response_model=DiscoveryAvailability, responses=errors)
    async def availability(request: Request, _: student):
        return await gateway.forward("availability", credential(request))

    @router.post("/search", response_model=DiscoveryOut, responses=errors)
    async def search(request: Request, _: student, body: DiscoveryIn | None = None):
        return await gateway.forward("search", credential(request), body or DiscoveryIn())

    @router.post("/interests", response_model=DiscoveryOut, responses=errors)
    async def interests(request: Request, _: student):
        return await gateway.forward("interests", credential(request))

    return router
