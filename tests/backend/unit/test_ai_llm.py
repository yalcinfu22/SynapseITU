"""WBS-14.5: LLM gateway. All tests use the fake LLM or a mocked HTTP transport, never a real model."""

import json
import logging
from typing import Annotated

import httpx
import pytest
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticCustomError

from app.ai.config import AISettings
from app.ai.errors import AIProviderError, AIResponseError, AITimeoutError
from app.ai.llm import (
    MAX_CHAT_RESPONSE_BYTES,
    LLMGateway,
    OpenAICompatibleChatBackend,
    request_schema,
)
from app.ai.testing import FakeLLM


class CvSummary(BaseModel):
    skills: list[str]
    interests: list[str]


VALID = '{"skills": ["Python"], "interests": ["NLP"]}'


def gateway(fake: FakeLLM, **kwargs) -> LLMGateway:
    return LLMGateway(fake, **({"timeout_s": 5, "max_retries": 2} | kwargs))


# ---- gateway behaviour -------------------------------------------------------------------


async def test_valid_answer_is_parsed_into_the_schema():
    result = await gateway(FakeLLM([VALID])).call("Summarize this CV", CvSummary, feature="test")
    assert result.output == CvSummary(skills=["Python"], interests=["NLP"])
    assert result.attempts == 1


async def test_invalid_answer_is_retried_with_feedback():
    fake = FakeLLM(['{"skills": "Python"}', VALID])
    result = await gateway(fake).call("Summarize this CV", CvSummary, feature="test")
    assert result.output.skills == ["Python"]
    assert result.attempts == 2
    retry_messages = fake.calls[1]["messages"]
    assert retry_messages[:-1] == fake.calls[0]["messages"]
    assert "schema" in retry_messages[-1]["content"]


async def test_invalid_answers_raise_after_the_last_retry():
    fake = FakeLLM(["not json"] * 3)
    with pytest.raises(AIResponseError):
        await gateway(fake, max_retries=2).call("Summarize", CvSummary, feature="test")
    assert len(fake.calls) == 3


async def test_transient_provider_error_is_retried():
    fake = FakeLLM([AIProviderError("503", retryable=True), VALID])
    result = await gateway(fake).call("Summarize", CvSummary, feature="test")
    assert result.attempts == 2


async def test_permanent_provider_error_is_not_retried():
    fake = FakeLLM([AIProviderError("401 bad key", retryable=False), VALID])
    with pytest.raises(AIProviderError):
        await gateway(fake).call("Summarize", CvSummary, feature="test")
    assert len(fake.calls) == 1


async def test_slow_answer_raises_timeout_so_the_feature_can_fall_back():
    fake = FakeLLM([VALID], delay_s=1.0)
    with pytest.raises(AITimeoutError):
        await gateway(fake, timeout_s=0.05).call("Summarize", CvSummary, feature="test")


async def test_timeout_covers_all_retries_together():
    fake = FakeLLM(["not json", "not json", VALID], delay_s=0.04)
    with pytest.raises(AITimeoutError):
        await gateway(fake, timeout_s=0.1).call("Summarize", CvSummary, feature="test")


async def test_token_usage_of_all_attempts_is_recorded():
    records = []
    fake = FakeLLM(["not json", VALID], prompt_tokens=100, completion_tokens=20)
    await gateway(fake, on_usage=records.append).call("Summarize", CvSummary, feature="cv")
    [usage] = records
    assert (usage.feature, usage.kind, usage.model) == ("cv", "llm", "fake-llm")
    assert (usage.prompt_tokens, usage.completion_tokens, usage.attempts) == (200, 40, 2)


async def test_usage_is_also_recorded_when_the_call_fails():
    records = []
    with pytest.raises(AIResponseError):
        await gateway(FakeLLM(["x"] * 3), on_usage=records.append).call(
            "Summarize", CvSummary, feature="cv"
        )
    assert records[0].attempts == 3
    assert records[0].ok is False


async def test_default_usage_log_has_counts_but_no_prompt_text(caplog):
    caplog.set_level(logging.INFO, logger="app.ai.usage")
    await gateway(FakeLLM([VALID])).call("SECRET CV TEXT", CvSummary, feature="cv")
    assert "feature=cv" in caplog.text
    assert "SECRET CV TEXT" not in caplog.text


# ---- safe retries (#119, NFR-07, NFR-19) ----------------------------------------------------
# The rejected answer can hold personal data or text the model copied from the prompt. A retry
# repeats the original messages and adds only safe feedback: field paths from the schema, the
# Pydantic message of a schema constraint, or the error code of a feature's own check.

SECRET = "ayse.yilmaz@mail.example"


class Scored(BaseModel):
    skills: list[str]
    scores: dict[str, int] = {}

    @field_validator("skills")
    @classmethod
    def no_unknown_skill(cls, skills: list[str]) -> list[str]:
        if "Fortran" in skills:
            raise ValueError(f"unknown skill in {skills}")
        return skills


class Copied(BaseModel):
    phrase: str

    @field_validator("phrase")
    @classmethod
    def copied_from_the_text(cls, phrase: str) -> str:
        if phrase != "Python":
            raise PydanticCustomError("not_in_text", "copy a phrase from the text")
        return phrase


def sent_text(fake: FakeLLM) -> str:
    return json.dumps([call["messages"] for call in fake.calls])


async def retried_once(fake: FakeLLM, schema: type[BaseModel]) -> str:
    """The feedback message of the retry."""
    await gateway(fake).call("Summarize", schema, feature="test")
    assert len(fake.calls) == 2
    return fake.calls[1]["messages"][-1]["content"]


async def test_a_retry_does_not_send_the_rejected_answer_back():
    fake = FakeLLM([f'{{"skills": "{SECRET}"}}', '{"skills": ["Python"]}'])
    await retried_once(fake, Scored)
    assert SECRET not in sent_text(fake)
    assert all(m["role"] != "assistant" for m in fake.calls[1]["messages"])


async def test_the_feedback_names_the_field_and_the_schema_rule():
    feedback = await retried_once(FakeLLM(['{"skills": "Python"}', VALID]), CvSummary)
    assert "skills" in feedback and "valid array" in feedback
    feedback = await retried_once(FakeLLM(['{"skills": []}', VALID]), CvSummary)
    assert "interests" in feedback and "required" in feedback


async def test_the_message_of_a_validator_with_values_is_not_sent():
    fake = FakeLLM([f'{{"skills": ["Fortran", "{SECRET}"]}}', '{"skills": ["Python"]}'])
    feedback = await retried_once(fake, Scored)
    assert "skills" in feedback and "value_error" in feedback
    assert SECRET not in sent_text(fake)


async def test_a_check_of_the_feature_sends_its_code_not_its_message():
    fake = FakeLLM([f'{{"phrase": "{SECRET}"}}', '{"phrase": "Python"}'])
    feedback = await retried_once(fake, Copied)
    assert "phrase: not_in_text" in feedback
    assert "copy a phrase" not in feedback
    assert SECRET not in sent_text(fake)


class Built(BaseModel):
    phrase: str

    @field_validator("phrase")
    @classmethod
    def built_message(cls, phrase: str) -> str:
        # #92 review: a message built with values has no ctx, but it is not fixed.
        raise PydanticCustomError("not_in_text", f"{phrase} is not in the text")


class OddCode(BaseModel):
    phrase: str

    @field_validator("phrase")
    @classmethod
    def odd_code(cls, phrase: str) -> str:
        raise PydanticCustomError(f"bad {phrase}", "fixed")


async def test_a_message_built_with_values_is_not_sent():
    fake = FakeLLM([f'{{"phrase": "{SECRET}"}}', '{"phrase": "x"}', '{"phrase": "y"}'])
    with pytest.raises(AIResponseError) as error:
        await gateway(fake).call("Summarize", Built, feature="test")
    assert SECRET not in sent_text(fake)
    assert SECRET not in str(error.value)
    assert "phrase: not_in_text" in str(error.value)


async def test_a_code_that_is_not_a_plain_name_is_not_sent():
    fake = FakeLLM([f'{{"phrase": "{SECRET}"}}'] * 3)
    with pytest.raises(AIResponseError) as error:
        await gateway(fake).call("Summarize", OddCode, feature="test")
    assert SECRET not in sent_text(fake)
    assert SECRET not in str(error.value)
    assert "phrase: invalid" in str(error.value)


async def test_keys_written_by_the_model_are_not_sent():
    fake = FakeLLM([f'{{"skills": ["Python"], "scores": {{"{SECRET}": "high"}}}}', VALID])
    feedback = await retried_once(fake, Scored)
    assert "scores" in feedback
    assert SECRET not in sent_text(fake)


async def test_invalid_json_is_retried_without_the_text():
    fake = FakeLLM([f"Sure! {SECRET}", VALID])
    feedback = await retried_once(fake, CvSummary)
    assert "json" in feedback.lower()
    assert SECRET not in sent_text(fake)


async def test_the_error_and_the_usage_log_have_no_values_from_the_answer(caplog):
    caplog.set_level(logging.INFO, logger="app.ai.usage")
    fake = FakeLLM([f'{{"skills": ["Fortran", "{SECRET}"]}}'] * 3)
    with pytest.raises(AIResponseError) as error:
        await gateway(fake).call("Summarize", Scored, feature="test")
    assert "skills" in str(error.value)
    assert SECRET not in str(error.value)
    assert SECRET not in caplog.text
    assert len(fake.calls) == 3  # the retry limit is unchanged


async def test_system_prompt_comes_first():
    fake = FakeLLM([VALID])
    await gateway(fake).call("CV", CvSummary, feature="t", system="You extract skills.")
    assert fake.calls[0]["messages"][0] == {"role": "system", "content": "You extract skills."}


# ---- OpenAI-compatible HTTP backend ------------------------------------------------------


def settings(**kwargs) -> AISettings:
    return AISettings.from_env({"LLM_BASE_URL": "http://llm.test/v1", "LLM_MODEL": "m"} | kwargs)


def chat_reply(content: str, prompt_tokens: int = 7, completion_tokens: int = 3) -> dict:
    return {
        "model": "m",
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
    }


def backend_with(handler, **env) -> OpenAICompatibleChatBackend:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleChatBackend(settings(**env), client=client)


async def test_http_backend_sends_an_openai_compatible_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=chat_reply(VALID))

    backend = backend_with(handler, LLM_API_KEY="k")
    reply = await backend.complete([{"role": "user", "content": "hi"}], CvSummary)

    assert seen["url"] == "http://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["model"] == "m"
    assert seen["body"]["reasoning_effort"] == "none"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert seen["body"]["response_format"]["json_schema"]["schema"]["required"] == [
        "skills",
        "interests",
    ]
    assert (reply.content, reply.prompt_tokens, reply.completion_tokens) == (VALID, 7, 3)


async def test_http_backend_omits_empty_reasoning_effort_and_missing_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=chat_reply(VALID))

    await backend_with(handler, LLM_REASONING_EFFORT="").complete([], CvSummary)
    assert "reasoning_effort" not in seen["body"]
    assert seen["auth"] is None


@pytest.mark.parametrize(
    ("status", "retryable"), [(429, True), (500, True), (503, True), (400, False), (401, False)]
)
async def test_http_backend_marks_which_errors_can_be_retried(status, retryable):
    backend = backend_with(lambda request: httpx.Response(status, text="error"))
    with pytest.raises(AIProviderError) as err:
        await backend.complete([], CvSummary)
    assert err.value.retryable is retryable


async def test_http_backend_turns_a_network_timeout_into_ai_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AITimeoutError):
        await backend_with(handler).complete([], CvSummary)


async def test_http_backend_rejects_an_answer_without_content():
    reply = {"choices": [{"message": {"content": None}}], "usage": {}}
    backend = backend_with(lambda request: httpx.Response(200, json=reply))
    with pytest.raises(AIResponseError):
        await backend.complete([], CvSummary)


@pytest.mark.parametrize(
    "body",
    [
        b"not json at all",
        b'["a list", "not an object"]',
        b'{"choices": []}' + b" " * MAX_CHAT_RESPONSE_BYTES,  # too large
    ],
)
async def test_http_backend_turns_a_malformed_body_into_a_response_error(body):
    backend = backend_with(lambda request: httpx.Response(200, content=body))
    with pytest.raises(AIResponseError) as error:
        await backend.complete([], CvSummary)
    assert "not json" not in str(error.value)


# ---- settings ----------------------------------------------------------------------------


def test_settings_defaults_follow_the_requirements():
    s = AISettings.from_env({})
    assert s.llm_timeout_s == 12  # NFR-17
    assert s.embedding_timeout_s == 4  # NFR-17
    assert s.embedding_dimensions == 1024  # WBS-14.3 column
    assert s.llm_base_url == s.embedding_base_url == "http://localhost:11434/v1"


def test_settings_read_overrides_from_the_environment():
    s = AISettings.from_env(
        {
            "LLM_TIMEOUT_SECONDS": "60",
            "LLM_MAX_RETRIES": "1",
            "LLM_API_KEY": "k",
            "EMBEDDING_BASE_URL": "http://emb.test/v1",
        }
    )
    assert (s.llm_timeout_s, s.llm_max_retries) == (60, 1)
    assert s.embedding_base_url == "http://emb.test/v1"
    assert s.embedding_api_key == "k"  # falls back to the LLM key


def test_settings_repr_hides_the_api_keys():
    assert "secret-key" not in repr(AISettings.from_env({"LLM_API_KEY": "secret-key"}))


# ---- request form for strict servers -----------------------------------------------------


class StrictInner(BaseModel):
    level: int = Field(ge=1, le=5)


class StrictOuter(BaseModel):
    count: int = Field(ge=0, le=10)
    inner: StrictInner
    others: list[StrictInner] = Field(min_length=1, max_length=3)


class NamedBounds(BaseModel):
    minimum: int = Field(ge=0)
    maximum: int


class Scores(BaseModel):
    scores: dict[str, Annotated[int, Field(ge=0)]]


def recording_backend(**env) -> tuple[OpenAICompatibleChatBackend, list[dict]]:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=chat_reply(VALID))

    return backend_with(handler, **env), bodies


async def test_http_backend_sends_a_strict_schema_with_closed_objects():
    backend, bodies = recording_backend()
    await backend.complete([{"role": "user", "content": "hi"}], StrictOuter)

    json_schema = bodies[0]["response_format"]["json_schema"]
    assert json_schema["strict"] is True
    assert json_schema["schema"]["additionalProperties"] is False
    assert json_schema["schema"]["$defs"]["StrictInner"]["additionalProperties"] is False


async def test_http_backend_removes_bounds_but_keeps_the_model_schema(monkeypatch):
    own = StrictOuter.model_json_schema()
    # The same dict on every call, so a change to it shows here.
    monkeypatch.setattr(StrictOuter, "model_json_schema", lambda *args, **kwargs: own)
    backend, bodies = recording_backend()
    await backend.complete([{"role": "user", "content": "hi"}], StrictOuter)

    sent = bodies[0]["response_format"]["json_schema"]["schema"]
    count = sent["properties"]["count"]
    level = sent["$defs"]["StrictInner"]["properties"]["level"]
    assert "minimum" not in count and "maximum" not in count
    assert "minimum" not in level and "maximum" not in level
    assert "maxItems" not in sent["properties"]["others"]
    assert sent["properties"]["others"]["minItems"] == 1  # an accepted keyword stays
    assert (own["properties"]["count"]["minimum"], own["properties"]["count"]["maximum"]) == (0, 10)
    assert own["$defs"]["StrictInner"]["properties"]["level"]["maximum"] == 5
    assert own["properties"]["others"]["maxItems"] == 3
    assert "additionalProperties" not in own


def test_request_schema_keeps_fields_named_minimum_and_maximum():
    sent = request_schema(NamedBounds)

    assert set(sent["properties"]) == {"minimum", "maximum"}
    assert sent["required"] == ["minimum", "maximum"]
    assert "minimum" not in sent["properties"]["minimum"]  # its own schema is walked
    assert sent["properties"]["minimum"]["type"] == "integer"


def test_request_schema_keeps_the_value_schema_of_a_dict_field():
    sent = request_schema(Scores)

    assert sent["additionalProperties"] is False
    assert sent["properties"]["scores"]["additionalProperties"] == {"type": "integer"}


async def test_http_backend_sends_temperature_zero_by_default():
    backend, bodies = recording_backend()
    await backend.complete([{"role": "user", "content": "hi"}], CvSummary)

    assert AISettings.from_env({}).llm_temperature == 0
    assert bodies[0]["temperature"] == 0


async def test_http_backend_leaves_out_an_empty_temperature_on_both_paths():
    backend, bodies = recording_backend(LLM_TEMPERATURE="")
    await backend.complete([{"role": "user", "content": "hi"}], CvSummary)
    await backend.complete_with_tools([{"role": "user", "content": "hi"}], [], CvSummary)

    assert backend.settings.llm_temperature is None
    assert len(bodies) == 2
    assert all("temperature" not in body for body in bodies)


class Walked(BaseModel):
    maybe: Annotated[int, Field(ge=0)] | None  # anyOf
    pair: tuple[Annotated[int, Field(le=9)], str]  # prefixItems
    rows: list[Annotated[int, Field(ge=1)]]  # items


def test_request_schema_removes_bounds_inside_unions_tuples_and_lists():
    own = json.dumps(Walked.model_json_schema())
    sent = json.dumps(request_schema(Walked))

    assert '"minimum"' in own and '"maximum"' in own
    assert '"minimum"' not in sent and '"maximum"' not in sent


async def test_http_backend_sends_a_temperature_from_the_setting():
    backend, bodies = recording_backend(LLM_TEMPERATURE="0.3")
    await backend.complete([{"role": "user", "content": "hi"}], CvSummary)

    assert bodies[0]["temperature"] == 0.3
    assert settings(LLM_TEMPERATURE="  ").llm_temperature is None


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_settings_refuse_a_temperature_that_is_not_finite(value):
    with pytest.raises(ValueError, match="LLM_TEMPERATURE"):
        settings(LLM_TEMPERATURE=value)
