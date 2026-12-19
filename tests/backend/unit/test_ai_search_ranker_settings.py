"""The model settings of the Most Fitting ranker (WBS-8.2).

The ranker can use its own model server (``AI_SEARCH_LLM_*``), apart from ``LLM_*``. So one
installation can keep the CV summary on a local model and rank with a hosted model. The
ranker sends the skills and interests of the CV summary and the opportunity texts, never the CV.
"""

import logging
from unittest.mock import MagicMock

import pytest

from app.ai.config import AISettings
from app.ai_search.runtime import build_ai_search, ranker_settings

LOCAL = {
    "LLM_BASE_URL": "http://127.0.0.1:11434/v1",
    "LLM_MODEL": "local-model",
    "LLM_API_KEY": "local-key",
    "LLM_TIMEOUT_SECONDS": "90",
    "LLM_MAX_RETRIES": "1",
    "LLM_REASONING_EFFORT": "none",
    "LLM_TEMPERATURE": "0",
    "EMBEDDING_MODEL": "local-embedding",
}
HOSTED = {
    "AI_SEARCH_LLM_BASE_URL": "https://hosted.example/v1",
    "AI_SEARCH_LLM_MODEL": "hosted-model",
    "AI_SEARCH_LLM_API_KEY": "hosted-secret",
    "AI_SEARCH_LLM_TEMPERATURE": "",
    "AI_SEARCH_LLM_REASONING_EFFORT": "high",
    "AI_SEARCH_LLM_TIMEOUT_SECONDS": "30",
}


@pytest.mark.parametrize(
    "extra", [{}, {"AI_SEARCH_LLM_BASE_URL": ""}, {"AI_SEARCH_LLM_BASE_URL": "  "}]
)
def test_with_no_address_of_its_own_the_ranker_uses_the_llm_settings_as_before(extra):
    # The other AI_SEARCH_LLM_* values mean nothing without the address.
    env = LOCAL | extra | {"AI_SEARCH_LLM_MODEL": "ignored", "AI_SEARCH_LLM_API_KEY": "ignored"}

    assert ranker_settings(env) == AISettings.from_env(LOCAL)
    assert ranker_settings({}) == AISettings.from_env({})


def test_with_its_own_address_the_ranker_uses_its_own_model_settings():
    settings = ranker_settings(LOCAL | HOSTED)

    assert settings.llm_base_url == "https://hosted.example/v1"
    assert settings.llm_model == "hosted-model"
    assert settings.llm_api_key == "hosted-secret"
    assert settings.llm_temperature is None  # empty: the field is left out of the request
    assert settings.llm_reasoning_effort == "high"
    assert settings.llm_timeout_s == 30
    assert settings.llm_max_retries == 1  # the gateway rule, from LLM_MAX_RETRIES


def test_values_that_are_not_set_take_the_defaults_and_never_the_values_of_the_other_server():
    env = LOCAL | {
        "AI_SEARCH_LLM_BASE_URL": "https://hosted.example/v1",
        "AI_SEARCH_LLM_MODEL": "m",
    }
    settings, defaults = ranker_settings(env), AISettings()

    assert settings.llm_api_key == ""  # not "local-key": a key goes only to its own server
    assert settings.llm_timeout_s == defaults.llm_timeout_s  # 12 s (NFR-17), not the local 90
    assert settings.llm_temperature == defaults.llm_temperature
    assert settings.llm_reasoning_effort == defaults.llm_reasoning_effort


def test_the_other_features_and_the_embedding_still_see_the_llm_settings():
    env = LOCAL | HOSTED

    # What the CV summary and the chat read. The summary runtime of WBS-4.2 accepts only a
    # local address here, so the hosted address of the ranker must not show in it.
    assert AISettings.from_env(env) == AISettings.from_env(LOCAL)
    # The embedding of the ranker stays on the embedding settings (here: the local server).
    assert ranker_settings(env).embedding_base_url == "http://127.0.0.1:11434/v1"
    assert ranker_settings(env).embedding_api_key == "local-key"
    assert ranker_settings(env).embedding_model == "local-embedding"


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"AI_SEARCH_LLM_MODEL": ""}, "AI_SEARCH_LLM_MODEL"),
        ({"AI_SEARCH_LLM_MODEL": "  "}, "AI_SEARCH_LLM_MODEL"),
        ({"AI_SEARCH_LLM_TEMPERATURE": "nan"}, "AI_SEARCH_LLM_TEMPERATURE"),
        ({"AI_SEARCH_LLM_TIMEOUT_SECONDS": "soon"}, "AI_SEARCH_LLM_TIMEOUT_SECONDS"),
    ],
)
def test_a_wrong_value_stops_the_start_with_the_name_of_the_variable_and_not_its_value(
    change, name
):
    with pytest.raises(ValueError) as error:
        ranker_settings(LOCAL | HOSTED | change)

    assert name in str(error.value)
    assert "hosted-secret" not in str(error.value)


def test_the_key_of_the_ranker_is_not_in_the_text_form_of_the_settings():
    settings = ranker_settings(LOCAL | HOSTED)

    assert "hosted-secret" not in repr(settings) and "hosted-secret" not in str(settings)
    assert "local-key" not in repr(settings)


def test_the_application_builds_the_ranker_with_these_settings(monkeypatch, caplog):
    for name, value in (LOCAL | HOSTED).items():
        monkeypatch.setenv(name, value)
    with caplog.at_level(logging.DEBUG):
        search = build_ai_search(MagicMock(), MagicMock(), MagicMock())

    chat, embedding = search.ranker.llm.backend.settings, search.ranker.embedder.backend.settings
    assert (chat.llm_base_url, chat.llm_model) == ("https://hosted.example/v1", "hosted-model")
    assert search.ranker.llm.timeout_s == 30 and search.ranker.llm.max_retries == 1
    assert embedding.embedding_base_url == "http://127.0.0.1:11434/v1"
    assert embedding.embedding_model == "local-embedding"
    assert "hosted-secret" not in caplog.text and "local-key" not in caplog.text


def test_the_summary_runtime_keeps_its_local_rule_next_to_a_hosted_ranker():
    """Runs when the CV summary runtime of WBS-4.2 is in the tree (#190 or #205)."""
    runtime = pytest.importorskip("app.cv_summary.runtime")
    env = LOCAL | HOSTED | {"LLM_API_KEY": "", "SYNAPSEITU_CV_SUMMARY_ENABLED": "1"}

    summary = runtime.CvSummaryConfig.from_env(env)

    assert summary.settings.llm_base_url == "http://127.0.0.1:11434/v1"
    assert ranker_settings(env).llm_base_url == "https://hosted.example/v1"
