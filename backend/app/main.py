"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.candidate_ranking.api import router as candidate_ranking_router
from app.chatbot.api import router as chatbot_router
from app.db import create_engine, session_factory
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.service import OpportunityService
from app.security_headers import install_security_headers
from app.verification.api import router as verification_router


def create_app(
    opportunity_service: OpportunityService | None = None, *, database_url: str | None = None
) -> FastAPI:
    """``database_url`` connects the modules to PostgreSQL (``DATABASE_URL`` for the running
    app). Without it and without a service, the opportunity endpoints answer 503
    ``not_configured``: the running app has no stand-in data (Design Spec, Section 2, R3).
    Tests pass a service with the in-memory repository."""
    engine = create_engine(database_url) if database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:  # also when startup or shutdown fails (review of #68)
            if engine is not None:
                await engine.dispose()

    # docs_url=None: install_security_headers serves /docs with pinned assets (#129).
    app = FastAPI(title="SynapseITU API", version="0.1.0", docs_url=None, lifespan=lifespan)
    install_error_handlers(app)
    install_security_headers(app)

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
    app.include_router(verification_router)
    app.include_router(candidate_ranking_router)
    app.include_router(chatbot_router)
    return app


app = create_app(database_url=os.environ.get("DATABASE_URL"))
