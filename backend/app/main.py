"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.auth.api import service_factory
from app.auth.lifecycle import DEFAULT_SESSION_POLICY, SessionPolicy
from app.auth.tokens import AccessTokenConfig
from app.db import create_engine, session_factory
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.service import OpportunityService
from app.runtime import RuntimeConfig, mount_runtime


def create_app(
    opportunity_service: OpportunityService | None = None,
    *,
    database_url: str | None = None,
    auth_config: AccessTokenConfig | None = None,
    session_policy: SessionPolicy = DEFAULT_SESSION_POLICY,
    runtime: RuntimeConfig | None = None,
) -> FastAPI:
    """``database_url`` connects the modules to PostgreSQL (``DATABASE_URL`` for the running
    app). Without it and without a service, the opportunity endpoints answer 503
    ``not_configured``: the running app has no stand-in data (Design Spec, Section 2, R3).
    Tests pass a service with the in-memory repository.

    ``runtime`` (explicit, see ``app.runtime``) owns the database, token and browser settings and
    mounts the authentication, administration and notification routers."""
    if runtime is not None:
        if database_url is not None or auth_config is not None or opportunity_service is not None:
            raise ValueError("The runtime profile owns its service configuration.")
        database_url, auth_config = runtime.database_url, runtime.tokens
    engine = create_engine(database_url) if database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if engine is not None:
                await engine.dispose()

    app = FastAPI(title="SynapseITU API", version="0.1.0", lifespan=lifespan)
    install_error_handlers(app)
    app.state.auth_service_factory = (
        service_factory(session_factory(engine), auth_config, session_policy)
        if engine is not None and auth_config is not None
        else None
    )

    if opportunity_service is None and engine is not None:
        opportunity_service = OpportunityService(SqlOpportunityRepository(session_factory(engine)))
    app.state.opportunity_service = opportunity_service

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and the uptime monitor (MC-14)."""
        return {"status": "ok", "service": "backend"}

    app.include_router(opportunities_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    if runtime is not None and engine is not None:
        mount_runtime(app, session_factory(engine), runtime)
    return app


_runtime = RuntimeConfig.from_env(os.environ)
app = (
    create_app(runtime=_runtime)
    if _runtime is not None
    else create_app(database_url=os.environ.get("DATABASE_URL"))
)
