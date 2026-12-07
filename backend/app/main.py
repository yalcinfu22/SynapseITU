"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.ai_search.postgres import PostgresAISearch
from app.applications.api import router as applications_router
from app.applications.db_repository import (
    SqlApplicationRepository,
    SqlInterestRequestRepository,
)
from app.applications.interest_service import InterestRequestService
from app.applications.service import ApplicationService
from app.boards.api import router as boards_router
from app.boards.db_repository import SqlBoardRepository
from app.boards.service import BoardService
from app.credits.api import CreditOptionsReader
from app.credits.api import router as credits_router
from app.db import Database, create_engine
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.service import OpportunityService


def create_app(
    opportunity_service: OpportunityService | None = None,
    board_service: BoardService | None = None,
    application_service: ApplicationService | None = None,
    interest_request_service: InterestRequestService | None = None,
    *,
    database_url: str | None = None,
    credit_options_reader: CreditOptionsReader | None = None,
    postgres_ai_search: PostgresAISearch | None = None,
) -> FastAPI:
    """``database_url`` connects the modules to PostgreSQL (``DATABASE_URL`` for the running
    app). A module without storage answers 503 ``not_configured``: the running app has no
    stand-in data (Design Spec, Section 2, R3). Tests pass services with in-memory
    repositories."""
    engine = create_engine(database_url) if database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="SynapseITU API", version="0.1.0", lifespan=lifespan)
    install_error_handlers(app)
    app.state.ai_search_service = None
    if postgres_ai_search is not None:
        if credit_options_reader is not None:
            raise ValueError("PostgreSQL AI search supplies its own credit options reader")
        app.state.ai_search_service, credit_options_reader = postgres_ai_search.build()
    app.state.credit_options_reader = credit_options_reader

    if engine is not None and opportunity_service is None and board_service is None:
        # One Database: publishing an opportunity and creating its board share one
        # transaction (WBS-14.7). The board service is the opportunity service's
        # OpportunityEvents, and reads opportunities back for the owner's answers.
        database = Database(engine)
        board_service = BoardService(SqlBoardRepository(database))
        opportunity_service = OpportunityService(
            SqlOpportunityRepository(database), events=board_service
        )
        board_service.opportunities = opportunity_service
        # Profiles come with WBS-3.1: until then, applying answers 503 (R3). An accepted
        # student becomes a member through the boards module, in the same transaction.
        application_service = ApplicationService(
            SqlApplicationRepository(database),
            opportunity_service,
            memberships=board_service,
        )
        interest_request_service = InterestRequestService(
            SqlInterestRequestRepository(database), opportunity_service
        )
    app.state.opportunity_service = opportunity_service
    app.state.board_service = board_service
    app.state.application_service = application_service
    app.state.interest_request_service = interest_request_service

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and the uptime monitor (MC-14)."""
        return {"status": "ok", "service": "backend"}

    app.include_router(opportunities_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    app.include_router(boards_router)
    app.include_router(applications_router)
    app.include_router(credits_router)
    return app


app = create_app(database_url=os.environ.get("DATABASE_URL"))
