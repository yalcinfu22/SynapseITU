"""Independent Discovery ASGI application (WBS-8.3, FR-41, NFR-27).

Run separately from the main SynapseITU backend:

    uvicorn app.discovery.main:app --host 127.0.0.1 --port 8001
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.discovery.api import router
from app.discovery.http_boundary import DiscoveryCacheMiddleware, _discovery_unexpected_error
from app.discovery.runtime import DiscoveryRuntimeConfig, open_discovery_runtime
from app.discovery.service import DiscoveryService
from app.errors import install_error_handlers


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
