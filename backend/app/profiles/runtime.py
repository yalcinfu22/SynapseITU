"""Production composition for profile and private CV services.

The runtime owns its PostgreSQL engine, private storage adapter,
resource limits and worker lifecycle.

Authentication, administration and credit issuance retain
their original module ownership.
"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.ai_search.ports import FeatureSwitch
from app.cv_adaptor.runtime import CvAdaptorConfig, RunningCvAdaptor, build_cv_adaptor
from app.cv_summary.runtime import CvSummaryConfig, open_cv_summary_runtime
from app.errors import ApiError
from app.profiles.cv_cleanup import CvCleanupWorker
from app.profiles.cv_db_repository import create_cv_transactions
from app.profiles.cv_pdf import IsolatedPdfTextExtractor, PdfTextExtractor
from app.profiles.cv_service import CvDocumentService
from app.profiles.cv_storage import LocalPrivateCvStorage
from app.profiles.cv_summary_db_repository import (
    create_summary_transactions,
)
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.cv_summary_repository import CvSummaryGenerator
from app.profiles.cv_summary_worker import CvSummaryWorker
from app.profiles.db_repository import SqlProfileRepository
from app.profiles.runtime_config import (
    ProfileRuntimeConfig,
    ProfileRuntimeConfigError,
)
from app.profiles.runtime_limits import (
    BoundedPdfTextExtractor,
    CvUploadGate,
)
from app.profiles.service import (
    ProfileAccessDenied,
    ProfileResult,
    ProfileReward,
    ProfileService,
)
from app.profiles.updates import ProfileUpdate

logger = logging.getLogger(__name__)

RewardFactory = Callable[
    [AsyncSession],
    Awaitable[ProfileReward],
]


class TransactionalProfileService:
    """Give structured profiles committed transaction boundaries.

    The reward adapter receives the same database session as the
    profile repository.

    A successful HTTP response must not precede transaction commit.
    """

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        reward_factory: RewardFactory,
    ) -> None:
        self._sessions = sessions
        self._reward_factory = reward_factory

    async def get(
        self,
        user_id: UUID,
    ) -> ProfileResult:
        try:
            async with self._sessions.begin() as session:
                reward = await self._reward_factory(session)

                service = ProfileService(
                    repository=SqlProfileRepository(session),
                    reward=reward,
                )

                return await service.get(user_id)

        except ProfileAccessDenied:
            raise

        except (SQLAlchemyError, OSError):
            raise ApiError(
                503,
                "profile_unavailable",
                "Student profiles are temporarily unavailable.",
            ) from None

    async def update(
        self,
        user_id: UUID,
        update: ProfileUpdate,
    ) -> ProfileResult:
        try:
            async with self._sessions.begin() as session:
                reward = await self._reward_factory(session)

                service = ProfileService(
                    repository=SqlProfileRepository(session),
                    reward=reward,
                )

                return await service.update(
                    user_id,
                    update,
                )

        except ProfileAccessDenied:
            raise

        except (SQLAlchemyError, OSError):
            raise ApiError(
                503,
                "profile_unavailable",
                "Student profiles are temporarily unavailable.",
            ) from None


@dataclass(frozen=True, slots=True)
class RunningProfileRuntime:
    """Configured services available while the application is running."""

    profiles: TransactionalProfileService | None
    cv_service: CvDocumentService
    cv_storage: LocalPrivateCvStorage
    summary_reader: CvSummaryReader

    cleanup_worker: CvCleanupWorker
    summary_worker: CvSummaryWorker | None

    upload_gate: CvUploadGate
    cv_adaptor: RunningCvAdaptor | None = None


async def run_worker_loop(
    *,
    name: str,
    operation: Callable[[], Awaitable[str]],
    stop: asyncio.Event,
    poll_seconds: float,
) -> None:
    """Run one worker sequentially until cooperative shutdown.

    Expected recoverable job failures are handled by the worker.

    Unexpected failures are logged without exception messages,
    SQL parameters, filenames or private document content.
    """

    while not stop.is_set():
        try:
            outcome = await operation()

            if outcome == "exhausted":
                logger.warning(
                    "%s worker exhausted an automatic retry budget",
                    name,
                )

        except Exception as err:
            logger.error(
                "%s worker failure: %s",
                name,
                type(err).__name__,
            )

        if stop.is_set():
            break

        with suppress(TimeoutError):
            await asyncio.wait_for(
                stop.wait(),
                timeout=poll_seconds,
            )


async def _verify_schema(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """Reject runtime startup when required persistence is missing.

    These queries check the required tables and selected columns.

    Schema ownership and migration history remain the responsibility
    of the coordinated Alembic deployment process.
    """

    statements = (
        """
        SELECT id, role, verified_at, suspended_at
        FROM users
        LIMIT 0
        """,
        """
        SELECT user_id, education, skills, projects,
               interests, preferences
        FROM student_profiles
        LIMIT 0
        """,
        """
        SELECT id, user_id, storage_key, consent_version,
               consented_at, uploaded_at, size_bytes
        FROM cv_documents
        LIMIT 0
        """,
        """
        SELECT storage_key, owner_id, purpose, due_at, failed_attempts
        FROM cv_file_intents
        LIMIT 0
        """,
        """
        SELECT cv_document_id, status, summary,
               attempt_count, next_attempt_at,
               claim_token, lease_until
        FROM cv_summaries
        LIMIT 0
        """,
        """
        SELECT dispatch_id, owner_id, cv_document_id, claim_token, admitted_at
        FROM cv_summary_dispatch_intents
        LIMIT 0
        """,
    )

    try:
        async with sessions.begin() as session:
            for statement in statements:
                await session.execute(
                    text(statement),
                )

    except (SQLAlchemyError, OSError):
        raise ProfileRuntimeConfigError("Required profile persistence is unavailable.") from None


@asynccontextmanager
async def open_profile_runtime(
    config: ProfileRuntimeConfig,
    *,
    reward_factory: RewardFactory | None = None,
    switches: FeatureSwitch | None = None,
    generator: CvSummaryGenerator | None = None,
    extractor: PdfTextExtractor | None = None,
    run_workers: bool = True,
    cv_adaptor_config: CvAdaptorConfig | None = None,
    cv_summary_config: CvSummaryConfig | None = None,
) -> AsyncIterator[RunningProfileRuntime]:
    """Construct and safely dispose the configured profile runtime.

    Summary processing requires an explicit administration switch
    and a consent-compatible generator.

    Structured profile writes require the real transactional reward
    adapter. No substitute reward implementation is created here.
    """

    if (switches is None) != (generator is None):
        raise ProfileRuntimeConfigError(
            "Summary processing requires both switch and generator adapters."
        )

    if cv_summary_config is not None:
        if switches is not None or generator is not None:
            raise ProfileRuntimeConfigError(
                "Choose configured CV summary or injected adapters, not both."
            )
        cv_summary_config.validate_profile(config)

    engine = create_async_engine(
        config.database_url,
        isolation_level="READ COMMITTED",
        pool_size=config.pool_size,
        max_overflow=0,
        pool_timeout=5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "timeout": 5,
        },
    )

    stop = asyncio.Event()

    tasks: list[asyncio.Task[None]] = []
    cv_adaptor = None
    summary_stack = AsyncExitStack()

    try:
        sessions = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

        await _verify_schema(sessions)

        try:
            storage = LocalPrivateCvStorage(
                config.storage_root,
                expected_storage_id=config.storage_id,
            )
        except (OSError, ValueError):
            raise ProfileRuntimeConfigError(
                "Private CV storage identity is unavailable or invalid."
            ) from None

        # Refuse an existing Unix directory with permissions
        # granting access to other users or groups.
        #
        # Windows deployments require separately configured ACLs.
        if os.name == "posix":
            metadata = config.storage_root.stat()

            if metadata.st_mode & 0o077 or metadata.st_uid != os.getuid():
                raise ProfileRuntimeConfigError("Private CV storage requires owner-only access.")

        bounded_extractor = BoundedPdfTextExtractor(
            extractor if extractor is not None else IsolatedPdfTextExtractor(),
            limit=config.max_pdf_extractions,
        )

        cv_transactions = create_cv_transactions(
            sessions,
        )

        summary_transactions = create_summary_transactions(
            sessions,
        )

        cv_service = CvDocumentService(
            transactions=cv_transactions,
            storage=storage,
            extractor=bounded_extractor,
            consent_policy=config.consent_policy,
            upload_window=config.upload_window,
        )

        summary_reader = CvSummaryReader(
            transactions=summary_transactions,
            consent_policy=config.consent_policy,
        )

        cleanup_worker = CvCleanupWorker(
            transactions=cv_transactions,
            storage=storage,
            retry_delay=config.cleanup_retry_delay,
        )

        profiles = None

        if reward_factory is not None:
            profiles = TransactionalProfileService(
                sessions,
                reward_factory,
            )

        summary_worker = None

        if cv_summary_config is not None:
            switches, generator = await summary_stack.enter_async_context(
                open_cv_summary_runtime(cv_summary_config, config, sessions)
            )

        if switches is not None and generator is not None:
            summary_worker = CvSummaryWorker(
                transactions=summary_transactions,
                storage=storage,
                extractor=bounded_extractor,
                generator=generator,
                switches=switches,
                consent_policy=config.consent_policy,
                lease_duration=config.summary_lease,
                retry_delay=config.summary_retry_delay,
            )

        cv_adaptor = await build_cv_adaptor(
            engine,
            sessions,
            storage=storage,
            extractor=bounded_extractor,
            consent=config.consent_policy,
            config=cv_adaptor_config,
        )

        runtime = RunningProfileRuntime(
            cv_adaptor=cv_adaptor,
            profiles=profiles,
            cv_service=cv_service,
            cv_storage=storage,
            summary_reader=summary_reader,
            cleanup_worker=cleanup_worker,
            summary_worker=summary_worker,
            upload_gate=CvUploadGate(
                config.max_uploads,
            ),
        )

        if run_workers:
            if cv_adaptor is not None:
                tasks.append(
                    asyncio.create_task(
                        run_worker_loop(
                            name="cv_adaptor_recovery",
                            operation=cv_adaptor.recover_once,
                            stop=stop,
                            poll_seconds=config.worker_poll_seconds,
                        )
                    )
                )

            tasks.append(
                asyncio.create_task(
                    run_worker_loop(
                        name="cv_cleanup",
                        operation=cleanup_worker.run_once,
                        stop=stop,
                        poll_seconds=config.worker_poll_seconds,
                    )
                )
            )

            if summary_worker is not None:
                tasks.append(
                    asyncio.create_task(
                        run_worker_loop(
                            name="cv_summary",
                            operation=summary_worker.run_once,
                            stop=stop,
                            poll_seconds=config.worker_poll_seconds,
                        )
                    )
                )

        yield runtime

    finally:
        # Do not cancel an ordinary in-flight filesystem operation.
        # Allow each worker to finish its current iteration first.
        stop.set()

        try:
            if tasks:
                await asyncio.gather(*tasks)

        finally:
            try:
                if cv_adaptor is not None:
                    await cv_adaptor.close()
            finally:
                try:
                    await summary_stack.aclose()
                finally:
                    await engine.dispose()
