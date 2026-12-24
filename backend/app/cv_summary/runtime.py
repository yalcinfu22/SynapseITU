"""Explicit local-only WBS-4.2 runtime, with the persisted admin switch."""

import math
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai import AISettings, LLMGateway
from app.credits.profile_runtime import SettingsSnapshots
from app.cv_summary.local_backend import LocalCvChatBackend
from app.cv_summary.service import CvSummaryService
from app.profiles.runtime_config import ProfileRuntimeConfig, ProfileRuntimeConfigError


@dataclass(frozen=True)
class CvSummaryConfig:
    settings: AISettings
    transport: httpx.MockTransport | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if (
            self.settings.llm_base_url not in self.settings.private_model_urls
            or self.settings.llm_api_key
            or not self.settings.llm_model.strip()
            or not math.isfinite(self.settings.llm_timeout_s)
            or not 0 < self.settings.llm_timeout_s <= 240
        ):
            raise ProfileRuntimeConfigError(
                "CV summary requires an approved local AI configuration."
            )
        if self.transport is not None and type(self.transport) is not httpx.MockTransport:
            raise ProfileRuntimeConfigError("Invalid offline test transport.")

    @classmethod
    def from_env(cls, environment: Mapping[str, str] | None = None) -> "CvSummaryConfig | None":
        env = os.environ if environment is None else environment
        enabled = env.get("SYNAPSEITU_CV_SUMMARY_ENABLED", "0")
        if enabled == "0":
            return None
        if enabled != "1":
            raise ProfileRuntimeConfigError("SYNAPSEITU_CV_SUMMARY_ENABLED must be 0 or 1.")
        try:
            settings = AISettings.from_env(env)
        except (ValueError, TypeError, OverflowError):
            raise ProfileRuntimeConfigError("Invalid CV summary AI settings.") from None
        return cls(settings)

    def validate_profile(self, profile: ProfileRuntimeConfig) -> None:
        if profile.consent_policy.external_services:
            raise ProfileRuntimeConfigError("CV summary requires a local-only consent policy.")
        # The gateway's deadline covers both immediate attempts. Leave room
        # for bounded extraction and claim/receipt database operations.
        if self.settings.llm_timeout_s + 30 >= profile.summary_lease.total_seconds():
            raise ProfileRuntimeConfigError("CV summary lease is too short for the AI deadline.")


@asynccontextmanager
async def open_cv_summary_runtime(
    config: CvSummaryConfig,
    profile: ProfileRuntimeConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> AsyncIterator[tuple[SettingsReader, CvSummaryService]]:
    config.validate_profile(profile)
    try:
        async with sessions.begin() as session:
            await session.execute(text("SELECT key, value FROM app_settings LIMIT 0"))
    except (SQLAlchemyError, OSError):
        raise ProfileRuntimeConfigError("Required CV summary settings are unavailable.") from None

    backend = LocalCvChatBackend(config.settings, transport=config.transport)
    async with backend.client:
        if not backend.recipient_is_local():
            raise ProfileRuntimeConfigError("CV summary recipient is not authorized.")
        yield (
            SettingsReader(SettingsSnapshots(sessions)),
            CvSummaryService(
                LLMGateway(backend, timeout_s=config.settings.llm_timeout_s, max_retries=1)
            ),
        )
