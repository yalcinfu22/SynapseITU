"""D4: the AI gateway must not carry personal data further than it has to (NFR-07, issue #119).

The marker below is synthetic. No real personal data is used.
"""

import logging

import pytest
from pydantic import BaseModel

from app.ai.errors import AIResponseError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM

MARKER = "SYNTHETIC-PRIVATE-MARKER-7431"


class Summary(BaseModel):
    skills: list[str]


BAD_REPLY = f'{{"skills": "{MARKER}"}}'
VALID = '{"skills": ["Python"]}'


def gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(fake, timeout_s=5, max_retries=2)


@pytest.mark.xfail(
    strict=True,
    reason="#119: the raw invalid model reply is sent back to the model in the retry request",
)
async def test_retry_request_does_not_resend_the_previous_raw_reply():
    fake = FakeLLM([BAD_REPLY, VALID])
    await gateway(fake).call("Summarize this CV", Summary, feature="test")
    retry_messages = fake.calls[1]["messages"]
    assert MARKER not in " ".join(m["content"] for m in retry_messages)


async def test_response_error_text_does_not_contain_the_model_reply():
    fake = FakeLLM([BAD_REPLY] * 3)
    with pytest.raises(AIResponseError) as caught:
        await gateway(fake).call("Summarize this CV", Summary, feature="test")
    assert MARKER not in str(caught.value)


async def test_usage_log_does_not_contain_prompt_or_reply(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeLLM([BAD_REPLY, VALID])
    await gateway(fake).call(f"Summarize {MARKER}", Summary, feature="test")
    assert MARKER not in caplog.text
