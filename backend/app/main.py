"""FastAPI application (WBS-14.2).

Feature modules add their routers here in their own pull requests. Conventions: ADR-0004.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from sqlalchemy import make_url

from app.admin.ai_usage import UsageReader, create_ai_usage_router
from app.admin.api import create_admin_router
from app.admin.moderation_api import moderation_router
from app.admin.moderation_delivery import deliver_moderation_notices
from app.admin.service import SettingsReader
from app.ai import build_embedding_client
from app.ai.usage_store import PostgresUsageStore, store_usage, usage_reader
from app.ai_search.api import router as ai_search_router
from app.ai_search.ports import FeatureSwitch
from app.ai_search.postgres import PostgresAISearch
from app.ai_search.ranking import Ranker
from app.ai_search.runtime import build_ai_search
from app.applications.api import router as applications_router
from app.applications.db_repository import (
    SqlApplicationRepository,
    SqlContacts,
    SqlInterestRequestRepository,
    SqlPeople,
)
from app.applications.export import ApplicationsExporter
from app.applications.interest_service import InterestRequestService
from app.applications.service import ApplicationService
from app.auth.deletion_confirmation import (
    DeletionConfirmationDeliveryWorker,
    account_deletion_confirmation_router,
)
from app.auth.erasure import prepare_account_erasure
from app.auth.runtime import (
    AuthSettings,
    deliver_deletion_confirmation_mails,
    mailer_from_env,
    mount_sessions,
)
from app.auth.user_directory import SqlUserDirectory
from app.boards.api import router as boards_router
from app.boards.db_repository import SqlBoardRepository
from app.boards.export import BoardsExporter
from app.boards.service import BoardService
from app.candidate_ranking.api import router as candidate_ranking_router
from app.candidate_ranking.runtime import build_candidate_ranking
from app.catalogue.api import router as catalogue_router
from app.chatbot.api import router as chatbot_router
from app.chatbot.runtime import ChatRuntimeConfig, open_chat_runtime
from app.credits.api import CreditOptionsReader
from app.credits.api import router as credits_router
from app.credits.board_events import BoardCreditEvents
from app.credits.boost_api import router as boost_router
from app.credits.profile_runtime import SettingsSnapshots, bind_profile_reward, credit_options
from app.credits.question_boosts import QuestionBoosts
from app.cv_adaptor.api import create_cv_adaptor_router
from app.cv_adaptor.runtime import CvAdaptorConfig, RuntimeRoutes
from app.cv_summary.runtime import CvSummaryConfig
from app.data_export.account import AccountExporter, ProfileExporter, SqlCredentials
from app.data_export.api import router as data_export_router
from app.data_export.jobs import SqlExportJobs
from app.data_export.service import DataExportService
from app.data_export.worker import ExportWorker
from app.db import Database, async_database_url, create_engine, session_factory
from app.delivery_worker import ENABLE_ENV
from app.discovery.gateway import DiscoveryGateway, create_discovery_gateway_router
from app.discovery.http_boundary import DiscoveryCacheMiddleware
from app.eligibility.api import router as eligibility_router
from app.eligibility.db_store import SqlEligibilityStore, SqlHiddenOpportunities
from app.eligibility.export import HiddenOpportunitiesExporter
from app.eligibility.service import EligibilityService
from app.errors import install_error_handlers
from app.knowledge_search.api import router as knowledge_search_router
from app.knowledge_search.db_repository import SqlKnowledgeSearchRepository
from app.knowledge_search.service import KnowledgeSearchService
from app.mailer import Mailer
from app.notifications.api import create_notification_router
from app.notifications.email import NotificationMailer, deliver_notification_mails
from app.notifications.producers import (
    ApplicationNotifications,
    BoardNotifications,
    InterestNotifications,
)
from app.notifications.service import NotificationService
from app.notifications.storage import PostgresNotifications
from app.opportunities.api import institutions_router
from app.opportunities.api import router as opportunities_router
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.export import OpportunitiesExporter
from app.opportunities.service import OpportunityService
from app.outbox import (
    PostgresOutbox,
    enqueue_file_erasure,
    enqueue_notification,
    require_delivery_schema,
)
from app.profiles.api import router as profiles_router
from app.profiles.cv_api import router as cv_router
from app.profiles.cv_pdf import PdfTextExtractor
from app.profiles.cv_summary_api import router as cv_summary_router
from app.profiles.cv_summary_repository import CvSummaryGenerator
from app.profiles.export import CvExporter
from app.profiles.runtime import RewardFactory, open_profile_runtime
from app.profiles.runtime_config import ProfileRuntimeConfig
from app.profiles.runtime_dependencies import install_profile_runtime_dependencies
from app.security_headers import install_security_headers
from app.suggestions.api import router as suggestions_router
from app.suggestions.db_repository import SqlSuggestionRepository
from app.suggestions.service import SuggestionService
from app.university_import.admin_api import create_admin_import_router
from app.university_import.admin_runtime import ImportStatusReader
from app.university_import.failure_notifications import deliver_import_failure_notices
from app.verification.api import router as verification_router


def create_app(
    opportunity_service: OpportunityService | None = None,
    board_service: BoardService | None = None,
    application_service: ApplicationService | None = None,
    interest_request_service: InterestRequestService | None = None,
    knowledge_search_service: KnowledgeSearchService | None = None,
    data_export_service: DataExportService | None = None,
    *,
    database_url: str | None = None,
    notification_delivery: bool = False,
    auth: AuthSettings | None = None,
    mailer: Mailer | None = None,
    moderation_enabled: bool = False,
    account_deletion_enabled: bool = False,
    profile_config: ProfileRuntimeConfig | None = None,
    profile_reward_factory: RewardFactory | None = None,
    cv_switches: FeatureSwitch | None = None,
    cv_generator: CvSummaryGenerator | None = None,
    cv_extractor: PdfTextExtractor | None = None,
    run_profile_workers: bool = True,
    cv_adaptor_config: CvAdaptorConfig | None = None,
    cv_summary_config: CvSummaryConfig | None = None,
    credit_options_reader: CreditOptionsReader | None = None,
    postgres_ai_search: PostgresAISearch | None = None,
    ai_ranker: Ranker | None = None,
    ai_usage_reader: UsageReader | None = None,
    chat_config: ChatRuntimeConfig | None = None,
    discovery_gateway: DiscoveryGateway | None = None,
) -> FastAPI:
    """``database_url`` connects the modules to PostgreSQL (``DATABASE_URL`` for the running
    app). A module without storage answers 503 ``not_configured``: the running app has no
    stand-in data (Design Spec, Section 2, R3). Tests pass services with in-memory
    repositories."""
    if moderation_enabled and (auth is None or not database_url):
        raise ValueError("Moderation requires authentication and PostgreSQL.")
    if account_deletion_enabled and (
        not database_url
        or make_url(async_database_url(database_url)).get_backend_name() != "postgresql"
        or auth is None
        or mailer is None
        or profile_config is None
        or auth.deletion_delivery_key is None
    ):
        raise ValueError(
            "Account deletion requires PostgreSQL, authentication, mailer, "
            "profiles and a dedicated deletion delivery key."
        )
    if discovery_gateway is not None and (auth is None or not database_url):
        raise ValueError("Discovery gateway requires configured bearer authentication")
    if auth is not None and not database_url:
        raise ValueError("the session routes need a database")
    if notification_delivery and (
        not database_url or board_service is not None or opportunity_service is not None
    ):
        raise ValueError("Notification delivery requires the PostgreSQL source services.")
    if (
        profile_config is not None
        and database_url is not None
        and profile_config.database_url != make_url(async_database_url(database_url))
    ):
        raise ValueError("profile and application runtime must use the same database")
    if chat_config is not None and (
        database_url is None or opportunity_service is not None or board_service is not None
    ):
        raise ValueError("Chatbot requires the real PostgreSQL opportunity runtime")
    if cv_adaptor_config is not None and profile_config is None:
        raise ValueError("CV Adaptor requires the private profile runtime")
    if cv_summary_config is not None:
        if profile_config is None:
            raise ValueError("CV summary requires the private profile runtime")
        if cv_switches is not None or cv_generator is not None:
            raise ValueError("Choose configured CV summary or injected adapters, not both")
        cv_summary_config.validate_profile(profile_config)
    engine = create_engine(database_url) if database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        jobs = []
        try:
            if (moderation_enabled or notification_delivery) and engine is not None:
                await require_delivery_schema(engine)
            async with AsyncExitStack() as stack:
                if profile_config is not None:
                    app.state.profile_runtime = await stack.enter_async_context(
                        open_profile_runtime(
                            profile_config,
                            reward_factory=profile_reward_factory,
                            switches=cv_switches,
                            generator=cv_generator,
                            extractor=cv_extractor,
                            run_workers=run_profile_workers,
                            cv_adaptor_config=cv_adaptor_config,
                            cv_summary_config=cv_summary_config,
                        )
                    )
                if chat_config is not None:
                    app.state.chat_service = await stack.enter_async_context(
                        open_chat_runtime(chat_config, database, eligibility_store)
                    )
                jobs = [asyncio.create_task(job()) for job in app.state.background_jobs]
                try:
                    yield
                finally:
                    app.state.profile_runtime = None
                    app.state.chat_service = None
        finally:  # also when startup or shutdown fails (review of #68)
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if engine is not None:
                await engine.dispose()

    # docs_url=None: install_security_headers serves /docs with pinned assets (#129).
    app = FastAPI(title="SynapseITU API", version="0.1.0", docs_url=None, lifespan=lifespan)
    install_error_handlers(app)
    install_security_headers(app)
    app.state.background_jobs = []
    app.state.profile_runtime = None
    app.state.chat_service = None
    if profile_config is not None:
        install_profile_runtime_dependencies(app)

    # AI usage records of this process go to the ai_usage table (#231); the admin dashboard
    # of AI usage reads them with app.state.ai_usage_reader (#220).
    app.state.ai_usage_reader = None
    if engine is not None:
        usage_store = PostgresUsageStore(engine)
        app.state.ai_usage_reader = usage_reader(usage_store)
        app.state.background_jobs.append(lambda: store_usage(usage_store))

    app.state.question_boosts = None
    app.state.candidate_ranking_service = None
    eligibility_service: EligibilityService | None = None
    if engine is not None and opportunity_service is None and board_service is None:
        # One Database: publishing an opportunity and creating its board share one
        # transaction (WBS-14.7). The board service is the opportunity service's
        # OpportunityEvents, and reads opportunities back for the owner's answers.
        database = Database(engine)
        board_repository = SqlBoardRepository(database)
        app.state.question_boosts = QuestionBoosts(database, board_repository)
        board_events = BoardCreditEvents(database, board_repository)
        board_service = BoardService(
            board_repository,
            events=BoardNotifications(database.session, board_events)
            if notification_delivery
            else board_events,
        )
        opportunity_service = OpportunityService(
            SqlOpportunityRepository(database), events=board_service
        )
        board_service.opportunities = opportunity_service
        eligibility_store = SqlEligibilityStore(database, opportunity_service)
        eligibility_service = EligibilityService(
            eligibility_store,
            hidden=SqlHiddenOpportunities(database),
            # The instant: a deadline ends at its time, as in the opportunity module.
            now=lambda: datetime.now(UTC),
        )
        # Use the same profile read for applications and search.
        application_service = ApplicationService(
            SqlApplicationRepository(database),
            opportunity_service,
            profiles=eligibility_store,
            memberships=board_service,
            people=SqlPeople(database),
            events=ApplicationNotifications(database.session) if notification_delivery else None,
        )
        interest_request_service = InterestRequestService(
            SqlInterestRequestRepository(database),
            opportunity_service,
            directory=SqlUserDirectory(database),
            contacts=SqlContacts(database),
            events=InterestNotifications(database.session) if notification_delivery else None,
        )
        # Without an embedding service the search answers from full text alone (FR-52).
        knowledge_search_service = KnowledgeSearchService(
            SqlKnowledgeSearchRepository(database),
            build_embedding_client(),
            switch=SettingsReader(SettingsSnapshots(session_factory(engine))),
        )
        # Each module exports its own tables (#140), all from one read-only snapshot. A test
        # can give its own service.
        if data_export_service is None:
            data_export_service = DataExportService(
                SqlCredentials(database),
                [
                    AccountExporter(database),
                    ProfileExporter(database),
                    CvExporter(
                        database,
                        lambda: getattr(app.state.profile_runtime, "cv_storage", None),
                        consent_version=profile_config.consent_policy.version
                        if profile_config
                        else None,
                    ),
                    ApplicationsExporter(database),
                    OpportunitiesExporter(database),
                    BoardsExporter(database),
                    HiddenOpportunitiesExporter(database),
                ],
                jobs=SqlExportJobs(session_factory(engine)),
                transaction=database.snapshot,
            )
        app.state.candidate_ranking_service = build_candidate_ranking(
            app.state, database, session_factory(engine)
        )
    # The AI search and the credit options share one allowance (WBS-11.1). With a database
    # the search is built from the real parts (app.ai_search.runtime); a test can give its own.
    if (
        postgres_ai_search is None
        and credit_options_reader is None
        and engine is not None
        and eligibility_service is not None
    ):
        postgres_ai_search = build_ai_search(
            app.state, session_factory(engine), eligibility_service, ranker=ai_ranker
        )
    app.state.ai_search_service = None
    if postgres_ai_search is not None:
        if credit_options_reader is not None:
            raise ValueError("PostgreSQL AI search supplies its own credit options reader")
        app.state.ai_search_service, credit_options_reader = postgres_ai_search.build()
    if credit_options_reader is None and engine is not None:
        credit_options_reader = credit_options(session_factory(engine))
    app.state.credit_options_reader = credit_options_reader
    app.state.opportunity_service = opportunity_service
    app.state.board_service = board_service
    app.state.eligibility_service = eligibility_service
    app.state.application_service = application_service
    app.state.interest_request_service = interest_request_service
    app.state.knowledge_search_service = knowledge_search_service
    app.state.data_export_service = data_export_service
    app.state.data_export_worker = None
    if engine is not None and data_export_service is not None:
        # Builds the exports, removes the expired files and sends their notices (#253).
        export_sessions = session_factory(engine)
        app.state.data_export_worker = ExportWorker(
            SqlExportJobs(export_sessions), data_export_service, PostgresOutbox(export_sessions)
        )
        app.state.background_jobs.append(app.state.data_export_worker.run)
    # The catalogue answers without a database; with one, published data adds its terms.
    app.state.suggestion_service = SuggestionService(
        SqlSuggestionRepository(Database(engine)) if engine is not None else None
    )

    if engine is not None and auth is not None:
        notifications = NotificationService(PostgresNotifications(session_factory(engine)))
        app.include_router(create_notification_router(notifications))
        app.include_router(create_ai_usage_router(ai_usage_reader or app.state.ai_usage_reader))
        app.state.background_jobs.append(
            lambda: deliver_import_failure_notices(session_factory(engine))
        )

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness endpoint for container health checks and the uptime monitor (MC-14)."""
        return {"status": "ok", "service": "backend"}

    if auth is not None and engine is not None:
        mount_sessions(app, engine, auth, mailer)

        async def import_status_connection() -> ImportStatusReader:
            return ImportStatusReader(engine)

        app.include_router(create_admin_import_router(import_status_connection))
        sessions = session_factory(engine)
        app.include_router(create_admin_router(sessions))
        if notification_delivery and mailer is not None:
            # E-mail copies of the notices that the delivery worker created.
            notice_mailer = NotificationMailer(sessions, mailer, auth.transport.origin)
            app.state.notification_mailer = notice_mailer
            app.state.background_jobs.append(lambda: deliver_notification_mails(notice_mailer))
        if moderation_enabled:
            queue = PostgresOutbox(sessions)
            app.include_router(moderation_router(sessions, auth.tokens, enqueue_notification))
            app.state.background_jobs.append(lambda: deliver_moderation_notices(queue))
        if (
            account_deletion_enabled
            and mailer is not None
            and auth.deletion_delivery_key is not None
        ):
            deletion_worker = DeletionConfirmationDeliveryWorker(
                sessions, auth.deletion_delivery_key, mailer, auth.transport.origin
            )
            app.state.deletion_confirmation_worker = deletion_worker
            app.include_router(
                account_deletion_confirmation_router(
                    sessions,
                    auth.tokens,
                    auth.deletion_delivery_key,
                    auth.transport,
                    prepare_account_erasure,
                    enqueue_file_erasure,
                )
            )
            app.state.background_jobs.append(
                lambda: deliver_deletion_confirmation_mails(deletion_worker)
            )
    if discovery_gateway is not None:
        app.add_middleware(DiscoveryCacheMiddleware)
        app.include_router(create_discovery_gateway_router(discovery_gateway))
    app.include_router(opportunities_router)
    app.include_router(institutions_router)
    app.include_router(boards_router)
    app.include_router(applications_router)
    app.include_router(eligibility_router)
    app.include_router(ai_search_router)
    app.include_router(credits_router)
    app.include_router(boost_router)
    app.include_router(profiles_router)
    app.include_router(cv_router)
    cv_adaptor = RuntimeRoutes(lambda: getattr(app.state.profile_runtime, "cv_adaptor", None))
    app.include_router(
        create_cv_adaptor_router(
            preflight=cv_adaptor,
            execution=cv_adaptor,
            records=cv_adaptor,
        )
    )
    app.include_router(cv_summary_router)
    app.include_router(knowledge_search_router)
    app.include_router(catalogue_router)
    app.include_router(suggestions_router)
    app.include_router(verification_router)
    app.include_router(candidate_ranking_router)
    app.include_router(chatbot_router)
    app.include_router(data_export_router)
    return app


app = create_app(
    database_url=os.environ.get("DATABASE_URL"),
    notification_delivery=os.environ.get(ENABLE_ENV) == "enabled",
    auth=AuthSettings.from_env(),
    mailer=mailer_from_env(),
    moderation_enabled=os.environ.get("SYNAPSEITU_MODERATION") == "enabled",
    account_deletion_enabled=os.environ.get("SYNAPSEITU_ACCOUNT_DELETION") == "enabled",
    profile_config=ProfileRuntimeConfig.from_env(),
    profile_reward_factory=bind_profile_reward,
    chat_config=ChatRuntimeConfig.from_env(),
    cv_adaptor_config=CvAdaptorConfig.from_env(),
    cv_summary_config=CvSummaryConfig.from_env(),
    discovery_gateway=DiscoveryGateway.from_env(),
)
