"""Opt-in local integration of Discovery with existing owner read interfaces.

The proposed separate runtime shares the database and bearer validation, but
does not mount the main API, access CV files, or execute profile workers.
"""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from uuid import UUID

from fastapi import FastAPI
from sqlalchemy import make_url

from app.admin.service import SettingsReader
from app.ai import AISettings
from app.auth.api import service_factory
from app.auth.lifecycle import DEFAULT_SESSION_POLICY
from app.auth.runtime import AuthSettings
from app.credits.profile_runtime import SettingsSnapshots
from app.db import PoolSettings, async_database_url, create_engine, session_factory
from app.discovery.ports import DiscoverySummary, OpportunityCandidate
from app.discovery.privacy import prepare_terms
from app.discovery.ranking import (
    MAX_CANDIDATES,
    DiscoveryCatalogueInvalid,
    DiscoveryCatalogueTooLarge,
    DiscoveryEmbedder,
)
from app.discovery.recipient import LocalDiscoveryEmbedder, require_local_recipient
from app.discovery.service import DiscoveryService, Source
from app.opportunities.discovery_catalogue import PublishedCatalogue
from app.profiles.cv_summary_db_repository import create_summary_transactions
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.discovery_reader import DiscoveryProfileReader
from app.profiles.runtime_config import ProfileRuntimeConfig


class DiscoveryRuntimeError(ValueError):
    """Sanitized configuration error."""


@dataclass(frozen=True)
class DiscoveryRuntimeConfig:
    database_url: str = field(repr=False)
    profiles: ProfileRuntimeConfig
    auth: AuthSettings = field(repr=False)
    embedding: AISettings | None

    def __post_init__(self) -> None:
        try:
            database = make_url(async_database_url(self.database_url))
        except Exception:
            raise DiscoveryRuntimeError("Invalid Discovery database configuration.") from None
        if database != self.profiles.database_url:
            raise DiscoveryRuntimeError("Discovery requires the same profile database.")
        if self.profiles.consent_policy.external_services:
            raise DiscoveryRuntimeError("Discovery requires a local-only CV consent policy.")
        if self.embedding is not None and (
            self.embedding.embedding_base_url not in self.embedding.private_model_urls
            or self.embedding.embedding_api_key
        ):
            raise DiscoveryRuntimeError("Discovery requires a local-only embedding recipient.")

    @classmethod
    def from_env(
        cls, environment: Mapping[str, str] | None = None
    ) -> "DiscoveryRuntimeConfig | None":
        env = os.environ if environment is None else environment
        enabled = env.get("SYNAPSEITU_DISCOVERY_ENABLED", "0")
        if enabled == "0":
            return None
        if enabled != "1":
            raise DiscoveryRuntimeError("SYNAPSEITU_DISCOVERY_ENABLED must be 0 or 1.")
        try:
            profiles = ProfileRuntimeConfig.from_env(env)
            auth = AuthSettings.from_env(env)
            database = env["DATABASE_URL"]
            semantic = env.get("SYNAPSEITU_DISCOVERY_EMBEDDINGS_ENABLED", "1")
            if profiles is None or auth is None or semantic not in ("0", "1"):
                raise ValueError
            ai = AISettings.from_env(env) if semantic == "1" else None
        except Exception:
            raise DiscoveryRuntimeError("Incomplete Discovery runtime configuration.") from None
        return cls(database, profiles, auth, ai)


class ReadySummaries:
    def __init__(self, reader: CvSummaryReader) -> None:
        self._reader = reader

    async def ready(self, student_id: str) -> DiscoverySummary | None:
        result = await self._reader.get(UUID(student_id))
        if result is None or result.status != "ready" or result.summary is None:
            return None
        return DiscoverySummary(
            skills=tuple(result.summary.skills), interests=tuple(result.summary.interests)
        )


class PublishedCandidates:
    def __init__(self, catalogue: PublishedCatalogue) -> None:
        self._catalogue = catalogue

    async def list_candidates(self) -> list[OpportunityCandidate]:
        try:
            rows = await self._catalogue.read(limit=MAX_CANDIDATES + 1)
            if len(rows) > MAX_CANDIDATES:
                raise DiscoveryCatalogueTooLarge(
                    "Discovery catalogue exceeds its processing budget."
                )
            return [OpportunityCandidate.model_validate(asdict(row)) for row in rows]
        except DiscoveryCatalogueTooLarge:
            raise
        except Exception:
            raise DiscoveryCatalogueInvalid("Published catalogue unavailable.") from None


class CurrentLocalPolicy:
    """Re-read owner-scoped source values at each admission.

    A profile-interest request uses explicitly stored interests without requiring
    a CV. A CV-based request can only use a current, consent-compatible ready
    summary. This does not authorize any external recipient.
    """

    def __init__(
        self,
        summaries: ReadySummaries,
        profiles: DiscoveryProfileReader,
        embedder: LocalDiscoveryEmbedder | None,
    ) -> None:
        self._summaries = summaries
        self._profiles = profiles
        self._embedder = embedder

    async def allows_source(
        self, student_id: str, *, source: Source, terms: tuple[str, ...] | None
    ) -> bool:
        if source == "profile_interests":
            current = await self._profiles.interests(student_id)
            return terms is None or prepare_terms(current) == terms

        if source != "cv_summary":
            return False
        summary = await self._summaries.ready(student_id)
        if terms is None:
            # Missing, pending, or outdated summaries cannot supply terms.
            # The owner reader still verifies the current student account.
            return True
        if summary is None:
            return False
        return terms == prepare_terms(summary.skills + summary.interests) or terms == prepare_terms(
            summary.interests
        )

    async def allows_embedding(
        self,
        student_id: str,
        *,
        source: Source,
        terms: tuple[str, ...],
        embedder: DiscoveryEmbedder,
    ) -> bool:
        if embedder is not self._embedder or self._embedder is None:
            return False
        require_local_recipient(embedder)
        if (
            self._embedder.settings.embedding_base_url
            not in self._embedder.settings.private_model_urls
        ):
            return False
        return await self.allows_source(student_id, source=source, terms=terms)


@asynccontextmanager
async def open_discovery_runtime(
    app: FastAPI, config: DiscoveryRuntimeConfig
) -> AsyncIterator[None]:
    """Own the standalone service's small pool and bearer validator lifecycle."""
    embedder = LocalDiscoveryEmbedder(config.embedding) if config.embedding is not None else None
    engine = create_engine(config.database_url, PoolSettings(size=2, max_overflow=2))
    try:
        sessions = session_factory(engine)
        summaries = ReadySummaries(
            CvSummaryReader(
                transactions=create_summary_transactions(sessions),
                consent_policy=config.profiles.consent_policy,
            )
        )
        profiles = DiscoveryProfileReader(sessions)
        app.state.auth_service_factory = service_factory(
            sessions, config.auth.tokens, DEFAULT_SESSION_POLICY
        )
        app.state.discovery_service = DiscoveryService(
            summaries=summaries,
            profiles=profiles,
            opportunities=PublishedCandidates(PublishedCatalogue(sessions)),
            switch=SettingsReader(SettingsSnapshots(sessions)),
            embedder=embedder,
            processing_policy=CurrentLocalPolicy(summaries, profiles, embedder),
        )
        yield
    finally:
        app.state.discovery_service = None
        app.state.auth_service_factory = None
        await engine.dispose()
