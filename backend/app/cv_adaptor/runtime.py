"""Explicit local-only CV Adaptor runtime composition."""

import math
import os
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai import AISettings, LLMGateway
from app.credits.cv_runs import CVRunCredits
from app.credits.profile_runtime import AllowanceQueries, SettingsSnapshots
from app.credits.service import PostgresCredits
from app.cv_adaptor.context_store import PostgresContextSource
from app.cv_adaptor.execution import CvAdaptorExecution
from app.cv_adaptor.postgres import PostgresRunStore
from app.cv_adaptor.service import CvAdaptorService
from app.cv_adaptor.workflow import CvAdaptorPreflight
from app.cv_summary.local_backend import LocalCvChatBackend
from app.db import Database
from app.errors import ApiError
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_pdf import PdfTextExtractor
from app.profiles.cv_storage import PrivateCvStorage
from app.profiles.runtime_config import ProfileRuntimeConfigError


@dataclass(frozen=True)
class CvAdaptorConfig:
    settings: AISettings
    transport: httpx.MockTransport | None = field(default=None, repr=False)

    def __post_init__(self):
        if (
            self.settings.llm_base_url not in self.settings.private_model_urls
            or self.settings.llm_api_key
            or not self.settings.llm_model.strip()
            or not math.isfinite(self.settings.llm_timeout_s)
            or not 0 < self.settings.llm_timeout_s <= 240
        ):
            raise ProfileRuntimeConfigError(
                "CV Adaptor requires an approved local AI configuration."
            )

        if self.transport is not None and type(self.transport) is not httpx.MockTransport:
            raise ProfileRuntimeConfigError("Invalid offline test transport.")

    @classmethod
    def from_env(cls):
        enabled = os.environ.get("SYNAPSEITU_CV_ADAPTOR_ENABLED", "0")

        if enabled == "0":
            return None

        if enabled != "1":
            raise ProfileRuntimeConfigError("SYNAPSEITU_CV_ADAPTOR_ENABLED must be 0 or 1.")

        return cls(AISettings.from_env())


@dataclass(frozen=True)
class RunningCvAdaptor:
    contexts: PostgresContextSource
    store: PostgresRunStore
    preflight: CvAdaptorPreflight
    execution: CvAdaptorExecution | None
    backend: LocalCvChatBackend | None

    async def recover_once(self) -> str:
        recovered = await self.store.recover_expired()
        return "recovered" if recovered else "idle"

    async def close(self) -> None:
        if self.backend is not None:
            await self.backend.client.aclose()


async def build_cv_adaptor(
    engine: AsyncEngine,
    sessions: async_sessionmaker[AsyncSession],
    *,
    storage: PrivateCvStorage,
    extractor: PdfTextExtractor,
    consent: CvConsentPolicy,
    config: CvAdaptorConfig | None,
) -> RunningCvAdaptor | None:
    async with sessions.begin() as session:
        available = await session.scalar(
            text("SELECT to_regclass('cv_adaptor_claims') IS NOT NULL")
        )

    if not available:
        if config is not None:
            raise ProfileRuntimeConfigError("Required CV Adaptor persistence is unavailable.")
        return None

    if config is not None and consent.external_services:
        raise ProfileRuntimeConfigError(
            "CV Adaptor requires the configured local-only consent policy."
        )

    contexts = PostgresContextSource(Database(engine), storage, extractor, consent)

    credits = PostgresCredits(
        AllowanceQueries(sessions),
        SettingsReader(SettingsSnapshots(sessions)),
    )

    store = PostgresRunStore(
        contexts.transaction,
        contexts,
        CVRunCredits(credits),
    )

    preflight = CvAdaptorPreflight(
        switch=contexts,
        cvs=contexts,
        opportunities=contexts,
        credits=contexts,
    )

    backend = None
    execution = None

    if config is not None:
        backend = LocalCvChatBackend(config.settings, transport=config.transport)

        if not backend.recipient_is_local():
            await backend.client.aclose()
            raise ProfileRuntimeConfigError("CV Adaptor recipient is not authorized.")

        generator = CvAdaptorService(
            LLMGateway(
                backend,
                timeout_s=config.settings.llm_timeout_s,
                max_retries=0,
            ),
            compact_ids=True,
        )

        execution = CvAdaptorExecution(
            store=store,
            generator=generator,
        )

    # Recovery remains available even when generation is not configured.
    return RunningCvAdaptor(contexts, store, preflight, execution, backend)


class RuntimeRoutes:
    """Resolve services only while the application lifespan is active."""

    def __init__(self, resolve: Callable[[], RunningCvAdaptor | None]) -> None:
        self.resolve = resolve

    def _runtime(self) -> RunningCvAdaptor:
        runtime = self.resolve()

        if runtime is None or runtime.execution is None:
            raise ApiError(503, "not_configured", "CV Adaptor is unavailable.")

        return runtime

    async def check(self, student, request):
        return await self._runtime().preflight.check(student, request)

    async def run(self, student, request):
        runtime = self._runtime()
        return await runtime.execution.run(student, request)

    async def read(self, student, adaptation_id):
        return await self._runtime().contexts.read(student, adaptation_id)

    async def decide(self, student, adaptation_id, ordinal, decision):
        return await self._runtime().contexts.decide(student, adaptation_id, ordinal, decision)

    async def original_pdf(self, student, adaptation_id, **context):
        return await self._runtime().contexts.original_pdf(student, adaptation_id, **context)
