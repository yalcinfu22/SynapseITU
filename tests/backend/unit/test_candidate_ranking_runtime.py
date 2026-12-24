"""Settings and wiring of the candidate ranking in the running application (WBS-8.4).
The adapters on PostgreSQL: integration/test_candidate_ranking_running_app.py."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai.config import COMPOSE_OLLAMA_URLS, LOOPBACK_OLLAMA_URL, OLLAMA_URL
from app.auth.current_user import CurrentUser, authenticate
from app.candidate_ranking.runtime import (
    MAX_TIMEOUT_S,
    build_candidate_ranking,
    ranking_settings,
)
from app.cv_summary.local_backend import LocalCvChatBackend
from app.main import create_app


def test_the_ranking_uses_the_llm_settings_by_default():
    settings = ranking_settings({"LLM_TIMEOUT_SECONDS": "30", "LLM_MODEL": "qwen3.5:9b"})
    assert (settings.llm_timeout_s, settings.llm_model) == (30, "qwen3.5:9b")


def test_the_ranking_can_have_its_own_time_limit():
    env = {"LLM_TIMEOUT_SECONDS": "12", "CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS": "120"}
    assert ranking_settings(env).llm_timeout_s == 120


@pytest.mark.parametrize("value", ["0", "-5", str(MAX_TIMEOUT_S + 1), "nan"])
def test_a_time_limit_out_of_range_is_refused(value):
    with pytest.raises(ValueError):
        ranking_settings({"CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS": value})


def test_without_a_database_the_ranking_is_not_configured():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: CurrentUser(
        id=uuid4(), role="owner", verified=True
    )
    with TestClient(app) as client:
        response = client.post(f"/opportunities/{uuid4()}/candidate-ranking")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"


# The CV summaries go only to an approved local model (WBS-4.2), as in CV Adaptor.


def build(env):
    return build_candidate_ranking(None, None, None, settings=ranking_settings(env))


def test_the_ranking_uses_the_local_model_with_its_own_checked_client():
    service = build({"LLM_BASE_URL": LOOPBACK_OLLAMA_URL})
    assert service is not None
    backend = service.gateway.backend
    assert type(backend) is LocalCvChatBackend and backend.recipient_is_local()


@pytest.mark.parametrize("url", COMPOSE_OLLAMA_URLS)
def test_in_the_ai_compose_the_compose_model_addresses_are_allowed(url):
    assert build({"LLM_BASE_URL": url, "SYNAPSEITU_LOCAL_AI_COMPOSE": "1"}) is not None


@pytest.mark.parametrize(
    "env",
    [
        {"LLM_BASE_URL": "https://api.example.com/v1"},
        {"LLM_BASE_URL": OLLAMA_URL},  # not the exact loopback address
        {"LLM_BASE_URL": COMPOSE_OLLAMA_URLS[0]},  # outside the AI Compose
        {"LLM_BASE_URL": LOOPBACK_OLLAMA_URL, "LLM_API_KEY": "secret"},
    ],
)
def test_another_model_address_gives_no_ranking_service(env):
    assert build(env) is None
