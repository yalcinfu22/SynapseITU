"""Local runtime configuration and source-admission regressions."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import make_url

from app.ai import AISettings
from app.auth.browser import CookieTransport
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.discovery.main import create_app
from app.discovery.ports import DiscoverySummary
from app.discovery.ranking import MAX_CANDIDATES, DiscoveryCatalogueTooLarge
from app.discovery.recipient import LOCAL_URL, LocalDiscoveryEmbedder
from app.discovery.runtime import (
    CurrentLocalPolicy,
    DiscoveryRuntimeConfig,
    DiscoveryRuntimeError,
    PublishedCandidates,
    ReadySummaries,
)
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.runtime_config import ProfileRuntimeConfig


@pytest.fixture
def config(tmp_path):
    database = "postgresql+asyncpg://test:secret@127.0.0.1/test"
    return DiscoveryRuntimeConfig(
        database_url=database,
        profiles=ProfileRuntimeConfig(
            database_url=make_url(database),
            storage_root=tmp_path,
            storage_id=uuid4(),
            consent_policy=CvConsentPolicy(revision="test", external_services=()),
        ),
        auth=AuthSettings(
            AccessTokenConfig(b"x" * 32, "synapseitu", "synapseitu"),
            CookieTransport("https://example.test"),
        ),
        embedding=None,
    )


def test_runtime_is_disabled_by_default_and_requires_explicit_configuration():
    assert DiscoveryRuntimeConfig.from_env({}) is None
    assert DiscoveryRuntimeConfig.from_env({"SYNAPSEITU_DISCOVERY_ENABLED": "0"}) is None
    with pytest.raises(DiscoveryRuntimeError):
        DiscoveryRuntimeConfig.from_env({"SYNAPSEITU_DISCOVERY_ENABLED": "1"})
    with pytest.raises(DiscoveryRuntimeError):
        DiscoveryRuntimeConfig.from_env({"SYNAPSEITU_DISCOVERY_ENABLED": "true"})


def test_runtime_uses_same_database_and_local_consent(config):
    with pytest.raises(DiscoveryRuntimeError, match="same profile database"):
        replace(config, database_url="postgresql://user:password@127.0.0.1/other")
    policy = CvConsentPolicy(revision="test", external_services=("external",))
    with pytest.raises(DiscoveryRuntimeError, match="local-only"):
        replace(config, profiles=replace(config.profiles, consent_policy=policy))
    with pytest.raises(DiscoveryRuntimeError, match="local-only"):
        replace(config, embedding=AISettings(embedding_base_url="https://example.test/v1"))
    with pytest.raises(DiscoveryRuntimeError, match="local-only"):
        replace(
            config,
            embedding=AISettings(embedding_base_url=LOCAL_URL, embedding_api_key="key"),
        )


@pytest.mark.parametrize(
    ("compose", "url"),
    [
        ("0", LOCAL_URL),
        ("1", "http://ollama:11434/v1"),
        ("1", "http://host.docker.internal:11434/v1"),
    ],
)
def test_explicit_environment_configuration(tmp_path, compose, url):
    root = str(tmp_path)
    database = "postgresql+asyncpg://test:test@127.0.0.1/test"
    env = {
        "SYNAPSEITU_DISCOVERY_ENABLED": "1",
        "SYNAPSEITU_DISCOVERY_EMBEDDINGS_ENABLED": "1",
        "DATABASE_URL": database,
        "SYNAPSEITU_PROFILES_ENABLED": "1",
        "SYNAPSEITU_PROFILES_DATABASE_URL": database,
        "SYNAPSEITU_PRIVATE_CV_ROOT": root,
        "SYNAPSEITU_PRIVATE_CV_STORAGE_ID": str(uuid4()),
        "SYNAPSEITU_CV_CONSENT_REVISION": "test",
        "SYNAPSEITU_CV_EXTERNAL_SERVICES": "[]",
        "AUTH_SIGNING_KEY": "x" * 32,
        "AUTH_ISSUER": "synapseitu",
        "AUTH_AUDIENCE": "synapseitu",
        "AUTH_BROWSER_ORIGIN": "https://example.test",
        "EMBEDDING_BASE_URL": url,
        "SYNAPSEITU_LOCAL_AI_COMPOSE": compose,
    }
    config = DiscoveryRuntimeConfig.from_env(env)
    assert config.embedding.embedding_base_url == url
    with pytest.raises(DiscoveryRuntimeError, match="local-only"):
        DiscoveryRuntimeConfig.from_env({**env, "EMBEDDING_BASE_URL": "https://example.invalid/v1"})
    with pytest.raises(DiscoveryRuntimeError, match="local-only"):
        DiscoveryRuntimeConfig.from_env({**env, "EMBEDDING_API_KEY": "denied"})
    env["SYNAPSEITU_DISCOVERY_EMBEDDINGS_ENABLED"] = "0"
    assert DiscoveryRuntimeConfig.from_env(env).embedding is None
    assert not list(Path(root).iterdir())


async def test_configured_lifespan_does_not_mount_other_routes_or_touch_files(config):
    app = create_app(runtime_config=config)
    assert app.state.discovery_service is None
    async with app.router.lifespan_context(app):
        assert app.state.discovery_service is not None
        assert app.state.auth_service_factory is not None
        assert not list(config.profiles.storage_root.iterdir())
        assert set(app.openapi()["paths"]) == {
            "/health",
            "/discovery/availability",
            "/discovery/search",
            "/discovery/interests",
        }
    assert app.state.discovery_service is None
    assert app.state.auth_service_factory is None


async def test_policy_rechecks_current_source_and_binds_recipient():
    summaries = AsyncMock(spec=ReadySummaries)
    summaries.ready.return_value = DiscoverySummary(skills=("Python",), interests=("Vision",))
    profiles = AsyncMock()
    profiles.interests.return_value = ("Robotics",)
    embedder = LocalDiscoveryEmbedder(AISettings(embedding_base_url=LOCAL_URL))
    policy = CurrentLocalPolicy(summaries, profiles, embedder)
    assert await policy.allows_source("student", source="profile_interests", terms=("Robotics",))
    assert await policy.allows_source("student", source="cv_summary", terms=("Python", "Vision"))
    assert await policy.allows_source("student", source="cv_summary", terms=("Vision",))
    assert await policy.allows_embedding(
        "student", source="cv_summary", terms=("Vision",), embedder=embedder
    )
    assert not await policy.allows_embedding(
        "student",
        source="cv_summary",
        terms=("Vision",),
        embedder=LocalDiscoveryEmbedder(AISettings(embedding_base_url=LOCAL_URL)),
    )
    summaries.ready.return_value = None
    assert not await policy.allows_source("student", source="cv_summary", terms=("Vision",))
    profiles.interests.return_value = ("Physics",)
    assert not await policy.allows_source(
        "student", source="profile_interests", terms=("Robotics",)
    )


async def test_catalogue_overflow_is_not_silently_truncated():
    catalogue = AsyncMock()
    catalogue.read.return_value = [None] * (MAX_CANDIDATES + 1)
    with pytest.raises(DiscoveryCatalogueTooLarge):
        await PublishedCandidates(catalogue).list_candidates()
    catalogue.read.assert_awaited_once_with(limit=MAX_CANDIDATES + 1)
