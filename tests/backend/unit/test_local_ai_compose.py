"""Demo-only local AI routing for CV Summary, CV Adaptor and Discovery."""

from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.ai.config import AISettings
from app.cv_adaptor.runtime import CvAdaptorConfig
from app.cv_summary.local_backend import LocalCvChatBackend
from app.cv_summary.runtime import CvSummaryConfig
from app.discovery.gateway import DiscoveryGateway
from app.discovery.recipient import DiscoveryRecipientDenied, LocalDiscoveryEmbedder
from app.discovery.runtime import CurrentLocalPolicy
from app.profiles.runtime_config import ProfileRuntimeConfigError

HOST = "http://host.docker.internal:11434/v1"
SERVICE = "http://ollama:11434/v1"


@pytest.mark.parametrize("url", [HOST, SERVICE])
async def test_compose_local_ai_requires_opt_in_and_checks_dispatch(url, monkeypatch):
    monkeypatch.delenv("DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS", raising=False)
    env = {
        "LLM_BASE_URL": url,
        "SYNAPSEITU_CV_SUMMARY_ENABLED": "1",
        "SYNAPSEITU_CV_ADAPTOR_ENABLED": "1",
    }
    for config in (CvSummaryConfig, CvAdaptorConfig):
        with pytest.raises(ProfileRuntimeConfigError):
            config(AISettings.from_env(env))
    with pytest.raises(DiscoveryRecipientDenied):
        LocalDiscoveryEmbedder(AISettings.from_env(env))

    env["SYNAPSEITU_LOCAL_AI_COMPOSE"] = "1"
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("EMBEDDING_BASE_URL", url)
    monkeypatch.setenv("EMBEDDING_MODEL", AISettings().embedding_model)
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("EMBEDDING_API_KEY", "")
    settings = CvSummaryConfig.from_env(env).settings
    assert CvAdaptorConfig.from_env().settings.llm_base_url == url
    backend = LocalCvChatBackend(settings)
    async with backend.client:
        assert backend.recipient_is_local()
        backend.settings = replace(settings, llm_base_url=url + "/other")
        assert not backend.recipient_is_local()

    embedder = LocalDiscoveryEmbedder(settings)
    profiles = AsyncMock()
    profiles.interests.return_value = ("Robotics",)
    policy = CurrentLocalPolicy(AsyncMock(), profiles, embedder)
    assert await policy.allows_embedding(
        "student", source="profile_interests", terms=("Robotics",), embedder=embedder
    )
    monkeypatch.setenv(
        "DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS",
        '[[ "https://example.invalid/v1", "other" ]]',
    )
    with pytest.raises(DiscoveryRecipientDenied):
        LocalDiscoveryEmbedder(settings)


@pytest.mark.parametrize(
    "url",
    [
        "http://ollama.example.invalid:11434/v1",
        "http://host.docker.internal:11435/v1",
        "http://user@ollama:11434/v1",
        SERVICE + "?proxy=1",
        HOST + "/",
        "https://example.invalid/v1",
    ],
)
def test_compose_rejects_other_destinations(url, monkeypatch):
    monkeypatch.delenv("DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS", raising=False)
    settings = AISettings.from_env({"SYNAPSEITU_LOCAL_AI_COMPOSE": "1", "LLM_BASE_URL": url})
    for config in (CvSummaryConfig, CvAdaptorConfig):
        with pytest.raises(ProfileRuntimeConfigError):
            config(settings)
    with pytest.raises(DiscoveryRecipientDenied):
        LocalDiscoveryEmbedder(settings)


async def test_gateway_compose_route_is_fixed(monkeypatch):
    config = {
        "SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED": "1",
        "SYNAPSEITU_DISCOVERY_ROUTE": "compose",
    }
    with pytest.raises(ValueError):
        DiscoveryGateway.from_env(
            {**config, "SYNAPSEITU_DISCOVERY_ROUTE": "http://example.invalid"}
        )
    gateway = DiscoveryGateway.from_env(config)

    def reply(request):
        assert str(request.url) == "http://discovery:8001/discovery/availability"
        assert request.headers["authorization"] == "Bearer synthetic"
        return httpx.Response(200, json={"enabled": True})

    monkeypatch.setattr(gateway, "_transport", httpx.MockTransport(reply))
    assert (await gateway.forward("availability", "synthetic")).enabled
