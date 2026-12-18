"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai import build_embedding_client
from app.ai_search.api import router as ai_search_router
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
from app.candidate_ranking.api import router as candidate_ranking_router
from app.chatbot.api import router as chatbot_router
from app.db import Database, create_engine
from app.delivery_worker import ENABLE_ENV
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.knowledge_search.api import router as knowledge_search_router
from app.knowledge_search.db_repository import SqlKnowledgeSearchRepository
from app.knowledge_search.service import KnowledgeSearchService
from app.notifications.producers import ApplicationNotifications, BoardNotifications
from app.opportunities.api import router as opportunities_router
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.service import OpportunityService
from app.outbox import require_delivery_schema
from app.security_headers import install_security_headers
from app.verification.api import router as verification_router


def create_app(
    opportunity_service: OpportunityService | None = None,
    board_service: BoardService | None = None,
    application_service: ApplicationService | None = None,
    interest_request_service: InterestRequestService | None = None,
    knowledge_search_service: KnowledgeSearchService | None = None,
    *,
    database_url: str | None = None,
    notification_delivery: bool = False,
) -> FastAPI:
    """``database_url`` connects the modules to PostgreSQL (``DATABASE_URL`` for the running
    app). A module without storage answers 503 ``not_configured``: the running app has no
    stand-in data (Design Spec, Section 2, R3). Tests pass services with in-memory
    repositories."""
    engine = create_engine(database_url) if database_url else None
    delivery_database: Database | None = None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            if delivery_database is None:
                yield
                return
            assert (
                engine is not None and board_service is not None and application_service is not None
            )
            await require_delivery_schema(engine)
            board_events, application_events = board_service.events, application_service.events
            board_service.events = BoardNotifications(delivery_database.session, board_events)
            application_service.events = ApplicationNotifications(delivery_database.session)
            try:
                yield
            finally:
                board_service.events = board_events
                application_service.events = application_events
        finally:  # also when startup or shutdown fails (review of #68)
            if engine is not None:
                await engine.dispose()

    # docs_url=None: install_security_headers serves /docs with pinned assets (#129).
    app = FastAPI(title="SynapseITU API", version="0.1.0", docs_url=None, lifespan=lifespan)
    install_error_handlers(app)
    install_security_headers(app)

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
        if notification_delivery:
            delivery_database = database
        interest_request_service = InterestRequestService(
            SqlInterestRequestRepository(database), opportunity_service
        )
        # Without an embedding service the search answers from full text alone (FR-52).
        knowledge_search_service = KnowledgeSearchService(
            SqlKnowledgeSearchRepository(database), build_embedding_client()
        )
    app.state.opportunity_service = opportunity_service
    app.state.board_service = board_service
    app.state.application_service = application_service
    app.state.interest_request_service = interest_request_service
    app.state.knowledge_search_service = knowledge_search_service

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and the uptime monitor (MC-14)."""
        return {"status": "ok", "service": "backend"}

    app.include_router(opportunities_router)
    app.include_router(boards_router)
    app.include_router(applications_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    app.include_router(knowledge_search_router)
    app.include_router(verification_router)
    app.include_router(candidate_ranking_router)
    app.include_router(chatbot_router)
    return app


app = create_app(
    database_url=os.environ.get("DATABASE_URL"),
    notification_delivery=os.environ.get(ENABLE_ENV) == "enabled",
)
