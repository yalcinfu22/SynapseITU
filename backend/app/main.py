"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests.
Conventions: ADR-0004.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai_search.api import router as ai_search_router
from app.ai_search.ports import FeatureSwitch
from app.eligibility.api import router as eligibility_router
from app.errors import install_error_handlers
from app.opportunities.api import router as opportunities_router
from app.opportunities.service import OpportunityService
from app.profiles.api import router as profiles_router
from app.profiles.cv_api import router as cv_router
from app.profiles.cv_pdf import PdfTextExtractor
from app.profiles.cv_summary_api import router as cv_summary_router
from app.profiles.cv_summary_repository import CvSummaryGenerator
from app.profiles.runtime import RewardFactory, open_profile_runtime
from app.profiles.runtime_config import ProfileRuntimeConfig
from app.profiles.runtime_dependencies import (
    install_profile_runtime_dependencies,
)


def create_app(
    opportunity_service: OpportunityService | None = None,
    *,
    profile_config: ProfileRuntimeConfig | None = None,
    profile_reward_factory: RewardFactory | None = None,
    cv_switches: FeatureSwitch | None = None,
    cv_generator: CvSummaryGenerator | None = None,
    cv_extractor: PdfTextExtractor | None = None,
    run_profile_workers: bool = True,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(
        application: FastAPI,
    ) -> AsyncIterator[None]:
        if profile_config is None:
            yield

            return

        async with open_profile_runtime(
            profile_config,
            reward_factory=profile_reward_factory,
            switches=cv_switches,
            generator=cv_generator,
            extractor=cv_extractor,
            run_workers=run_profile_workers,
        ) as runtime:
            application.state.profile_runtime = runtime

            try:
                yield

            finally:
                application.state.profile_runtime = None

    app = FastAPI(
        title="SynapseITU API",
        version="0.1.0",
        lifespan=lifespan,
    )

    install_error_handlers(app)

    # No stand-in data in the running application.
    app.state.opportunity_service = opportunity_service
    app.state.profile_runtime = None

    if profile_config is not None:
        install_profile_runtime_dependencies(app)

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and MC-14."""

        return {
            "status": "ok",
            "service": "backend",
        }

    app.include_router(opportunities_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    app.include_router(profiles_router)
    app.include_router(cv_router)
    app.include_router(cv_summary_router)

    return app


app = create_app(
    profile_config=ProfileRuntimeConfig.from_env(),
)
