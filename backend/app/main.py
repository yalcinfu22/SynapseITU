"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.candidate_ranking.api import router as candidate_ranking_router
from app.chatbot.api import router as chatbot_router
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.service import OpportunityService
from app.security_headers import install_security_headers
from app.verification.api import router as verification_router


def create_app(opportunity_service: OpportunityService | None = None) -> FastAPI:
    app = FastAPI(title="SynapseITU API", version="0.1.0", docs_url=None)
    install_error_handlers(app)
    install_security_headers(app)

    # No stand-in data in the running app (Design Spec, Section 2, R3): until the database
    # repository is wired in, the opportunity endpoints answer 503 not_configured. Tests pass
    # a service with the in-memory repository.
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


app = create_app()
