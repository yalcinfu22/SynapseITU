"""D4: the AI gateway must not carry personal data further than it has to (NFR-07, issue #119).

The markers are synthetic. No real personal data is used. Known failures are strict xfails that
accept only an AssertionError, so a crash, a timeout or a changed signature fails the test instead
of counting as the expected privacy failure, and a fix turns them into a visible XPASS. Setup and
retry-count problems call pytest.fail, which is not an AssertionError, so they are never expected.
"""

import json
import logging

import pytest
from pydantic import BaseModel, ConfigDict, field_validator

from app.ai.errors import AIResponseError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM

M1, M2, M3 = "SYNTHETIC-MARKER-ONE", "SYNTHETIC-MARKER-TWO", "SYNTHETIC-MARKER-THREE"
VALID = '{"skills": ["Python"]}'
KNOWN = pytest.mark.xfail(strict=True, raises=AssertionError, reason="#119")


class Summary(BaseModel):
    skills: list[str]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skills: list[str]


class Scores(BaseModel):
    scores: dict[str, int]


class Checked(BaseModel):
    skills: list[str]

    @field_validator("skills")
    @classmethod
    def no_marker(cls, value: list[str]) -> list[str]:
        for item in value:
            if "SYNTHETIC-MARKER" in item:
                raise ValueError(f"rejected value {item}")
        return value


def gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(fake, timeout_s=5, max_retries=2)


def sent(fake: FakeLLM, call: int) -> str:
    """Everything the provider receives in one request."""
    return json.dumps(fake.calls[call]["messages"])


def reply(**fields) -> str:
    return json.dumps(fields)


async def fail_then_succeed(schema, bad, valid):
    fake = FakeLLM([bad, valid])
    await gateway(fake).call("Summarize this CV", schema, feature="test")
    if len(fake.calls) != 2:  # setup problem: pytest.fail is never an expected failure
        pytest.fail(f"expected exactly one retry, got {len(fake.calls)} calls")
    return fake


async def fail_every_time(schema, replies):
    fake = FakeLLM(replies)
    with pytest.raises(AIResponseError) as caught:
        await gateway(fake).call("Summarize this CV", schema, feature="test")
    if len(fake.calls) != 3:
        pytest.fail(f"expected three attempts, got {len(fake.calls)} calls")
    return fake, str(caught.value)


# ---- the raw reply is sent back to the provider (#119) -----------------------------------


@KNOWN
async def test_retry_request_does_not_resend_the_raw_reply_in_a_value():
    fake = await fail_then_succeed(Summary, reply(skills=M1), VALID)
    assert M1 not in sent(fake, 1)


@KNOWN
async def test_retry_request_does_not_resend_the_raw_reply_in_an_unknown_key():
    fake = await fail_then_succeed(Strict, reply(skills=["a"], **{M1: 1}), VALID)
    assert M1 not in sent(fake, 1)


@KNOWN
async def test_every_retry_request_stays_free_of_all_earlier_replies():
    bad = [reply(skills=M1), reply(skills=M2), VALID]
    fake = FakeLLM(bad)
    await gateway(fake).call("Summarize this CV", Summary, feature="test")
    if len(fake.calls) != 3:
        pytest.fail(f"expected three attempts, got {len(fake.calls)} calls")
    assert M1 not in sent(fake, 2) and M2 not in sent(fake, 2)


# ---- validation locations and custom messages ----------------------------------------------


@KNOWN
async def test_retry_feedback_does_not_carry_a_marker_from_a_validation_location():
    # the key of a dict is part of the error location, and comes from the model reply
    fake = await fail_then_succeed(Scores, reply(scores={M1: "not-a-number"}), '{"scores": {}}')
    assert M1 not in fake.calls[1]["messages"][-1]["content"]


@KNOWN
async def test_retry_feedback_does_not_carry_a_marker_from_a_custom_validation_message():
    fake = await fail_then_succeed(Checked, reply(skills=[M1]), VALID)
    assert M1 not in fake.calls[1]["messages"][-1]["content"]


# ---- what must stay clean -----------------------------------------------------------------


async def test_feedback_for_a_wrong_type_value_has_no_value():
    fake = await fail_then_succeed(Summary, reply(skills=M1), VALID)
    feedback = fake.calls[1]["messages"][-1]["content"]
    assert M1 not in feedback and "skills" in feedback


async def test_response_error_has_no_value_after_all_retries():
    fake, text = await fail_every_time(
        Summary, [reply(skills=M1), reply(skills=M2), "not json " + M3]
    )
    assert all(marker not in text for marker in (M1, M2, M3))


@KNOWN
async def test_response_error_has_no_marker_from_a_validation_location():
    _, text = await fail_every_time(Scores, [reply(scores={M1: "x"})] * 3)
    assert M1 not in text


@KNOWN
async def test_response_error_has_no_marker_from_a_custom_validation_message():
    _, text = await fail_every_time(Checked, [reply(skills=[M1])] * 3)
    assert M1 not in text


async def test_usage_log_has_neither_prompt_nor_reply(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeLLM([reply(skills=M2), VALID])
    await gateway(fake).call(f"Summarize {M1}", Summary, feature="test")
    assert M1 not in caplog.text and M2 not in caplog.text
    assert "test" in caplog.text, "the usage record was not logged, so this test proves nothing"
