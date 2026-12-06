"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.ai_search.postgres import PostgresAISearch
from app.credits.api import CreditOptionsReader
from app.credits.api import router as credits_router
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService


def create_app(
    opportunity_service: OpportunityService | None = None,
    *,
    credit_options_reader: CreditOptionsReader | None = None,
    postgres_ai_search: PostgresAISearch | None = None,
) -> FastAPI:
    app = FastAPI(title="SynapseITU API", version="0.1.0")
    install_error_handlers(app)
    app.state.ai_search_service = None
    if postgres_ai_search is not None:
        if credit_options_reader is not None:
            raise ValueError("PostgreSQL AI search supplies its own credit options reader")
        app.state.ai_search_service, credit_options_reader = postgres_ai_search.build()
    app.state.credit_options_reader = credit_options_reader

    # Until the database version of the repository exists (after WBS-14.3), opportunities
    # are kept in memory and lost on restart.
    app.state.opportunity_service = opportunity_service or OpportunityService(
        InMemoryOpportunityRepository()
    )

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and the uptime monitor (MC-14)."""
        return {"status": "ok", "service": "backend"}

    app.include_router(opportunities_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    app.include_router(credits_router)
    return app


app = create_app()
