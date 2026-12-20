"""CV summary composition regressions without network or PostgreSQL."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import make_url

from app.ai import AISettings
from app.ai_search.runtime import RuntimeCvSummaries, build_ai_search
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.cv_summary.runtime import CvSummaryConfig, open_cv_summary_runtime
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.runtime_config import ProfileRuntimeConfig, ProfileRuntimeConfigError
from app.profiles.service import ProfileAccessDenied


def local_settings(**changes):
    return replace(AISettings(llm_base_url=LOCAL_CV_BASE_URL), **changes)


@pytest.fixture
def profile(tmp_path):
    return ProfileRuntimeConfig(
        database_url=make_url("postgresql+asyncpg://test@localhost/test"),
        storage_root=tmp_path,
        storage_id=uuid4(),
        consent_policy=CvConsentPolicy(revision="test", external_services=()),
    )


def test_default_off_does_not_parse_unrelated_settings():
    assert CvSummaryConfig.from_env({"LLM_TIMEOUT_SECONDS": "not-a-number"}) is None


def test_env_opt_in_and_local_policy():
    config = CvSummaryConfig.from_env(
        {
            "SYNAPSEITU_CV_SUMMARY_ENABLED": "1",
            "LLM_BASE_URL": LOCAL_CV_BASE_URL,
            "LLM_MAX_RETRIES": "8",
        }
    )
    assert config.settings.llm_base_url == LOCAL_CV_BASE_URL


@pytest.mark.parametrize(
    "changes",
    [
        {"SYNAPSEITU_CV_SUMMARY_ENABLED": "yes"},
        {"LLM_BASE_URL": "https://external.invalid/v1"},
        {"LLM_BASE_URL": "http://host.docker.internal:11434/v1"},
        {"LLM_API_KEY": "synthetic-secret"},
        {"LLM_MODEL": " "},
        {"LLM_TIMEOUT_SECONDS": "nan"},
        {"LLM_TIMEOUT_SECONDS": "0"},
        {"LLM_TIMEOUT_SECONDS": "241"},
        {"LLM_TIMEOUT_SECONDS": "synthetic-secret"},
    ],
)
def test_invalid_config_rejected_without_printing_secrets(changes):
    with pytest.raises(ProfileRuntimeConfigError) as err:
        CvSummaryConfig.from_env(
            {"SYNAPSEITU_CV_SUMMARY_ENABLED": "1", "LLM_BASE_URL": LOCAL_CV_BASE_URL, **changes}
        )
    assert "synthetic-secret" not in str(err.value)


def test_external_consent_and_short_lease_rejected(profile):
    config = CvSummaryConfig(local_settings())
    with pytest.raises(ProfileRuntimeConfigError, match="local-only"):
        config.validate_profile(
            replace(
                profile,
                consent_policy=CvConsentPolicy(
                    revision="other", external_services=("Example provider",)
                ),
            )
        )
    with pytest.raises(ProfileRuntimeConfigError, match="lease"):
        config.validate_profile(replace(profile, summary_lease=timedelta(seconds=30)))


def test_conflicting_or_missing_profile_wiring_rejected(profile):
    config = CvSummaryConfig(local_settings())
    with pytest.raises(ValueError, match="private profile runtime"):
        create_app(cv_summary_config=config)
    with pytest.raises(ValueError, match="injected adapters"):
        create_app(profile_config=profile, cv_summary_config=config, cv_switches=Mock())


class Sessions:
    def __init__(self, session):
        self.session = session

    @asynccontextmanager
    async def begin(self):
        yield self.session


async def test_owned_client_and_persisted_switch(profile):
    session = AsyncMock()
    session.execute.return_value = Mock()
    session.execute.return_value.tuples.return_value.all.return_value = [
        ("ai_feature.cv_summary", True),
    ]
    config = CvSummaryConfig(local_settings(llm_max_retries=8))
    async with open_cv_summary_runtime(config, profile, Sessions(session)) as (switch, service):
        assert await switch.is_on("cv_summary") is True
        assert service.gateway.max_retries == 1
        assert service.allows_cv_processing(external_services=())
        backend = service.gateway.backend
        assert not backend.client.is_closed
    assert backend.client.is_closed


async def test_client_closes_on_lifespan_error(profile):
    with pytest.raises(RuntimeError, match="synthetic startup failure"):
        async with open_cv_summary_runtime(
            CvSummaryConfig(local_settings()), profile, Sessions(AsyncMock())
        ) as (_, service):
            backend = service.gateway.backend
            raise RuntimeError("synthetic startup failure")
    assert backend.client.is_closed


async def test_settings_unavailable_fails_before_provider(profile):
    session = AsyncMock()
    session.execute.side_effect = OSError("synthetic-secret")
    calls = Mock()
    config = CvSummaryConfig(local_settings(), transport=httpx.MockTransport(calls))
    with pytest.raises(ProfileRuntimeConfigError, match="settings are unavailable") as err:
        async with open_cv_summary_runtime(config, profile, Sessions(session)):
            pytest.fail("Runtime opened without settings")
    assert "synthetic-secret" not in str(err.value)
    calls.assert_not_called()


async def test_consumer_port_resolves_current_reader_and_never_caches():
    student = str(uuid4())
    reader = Mock()
    reader.text = AsyncMock(return_value='{"skills":["Python"],"interests":[]}')
    state = SimpleNamespace(profile_runtime=None)
    port = RuntimeCvSummaries(state)
    assert await port.text(student) is None
    state.profile_runtime = SimpleNamespace(summary_reader=reader)
    assert await port.text("malformed") is None
    reader.text.assert_not_called()
    assert await port.text(student) == reader.text.return_value
    reader.text.side_effect = ProfileAccessDenied("no longer eligible")
    assert await port.text(student) is None
    state.profile_runtime = None
    assert await port.text(student) is None


async def test_postgres_ai_search_consumes_the_existing_profile_runtime_reader():
    state = SimpleNamespace(profile_runtime=None)
    composition = build_ai_search(state, Mock(), Mock(), ranker=Mock())
    service, _ = composition.build()
    assert await service.summaries.text(str(uuid4())) is None
    reader = Mock()
    reader.text = AsyncMock(return_value='{"skills":["Python"],"interests":[]}')
    state.profile_runtime = SimpleNamespace(summary_reader=reader)
    assert await service.summaries.text(str(uuid4())) == reader.text.return_value
    state.profile_runtime = None
    assert await service.summaries.text(str(uuid4())) is None
