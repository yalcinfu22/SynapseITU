"""WBS-10.3 / 14.5: tool calls through the LLM gateway (Design Spec 4.5.3, 5.2).

One step: the model either asks for tool calls or gives the final answer. The feature runs the
tools and calls again. All tests use the fake LLM or a mocked HTTP transport, never a real model.
"""

import json
from dataclasses import dataclass
from typing import Any, Literal

import httpx
import pytest
from pydantic import BaseModel

from app.ai.config import AISettings
from app.ai.errors import AIResponseError, AITimeoutError
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.ai.testing import FakeLLM
from app.ai.tools import ToolCall, tool_result_message


class Answer(BaseModel):
    kind: Literal["answer", "not_in_data"]
    text: str


VALID = '{"kind": "answer", "text": "There are two labs."}'


@dataclass(frozen=True)
class Spec:
    """The neutral form of a tool definition (the fields of ChatbotTools.definitions in #59)."""

    name: str
    description: str
    input_schema: dict[str, Any]


SEARCH = Spec(
    "search_opportunities",
    "Search the open opportunities by keywords.",
    {"type": "object", "properties": {"query": {"type": "string"}}},
)

MESSAGES = [
    {"role": "system", "content": "You answer from platform data only."},
    {"role": "user", "content": "Which labs work on robotics?"},
]


def gateway(fake: FakeLLM, **kwargs) -> LLMGateway:
    return LLMGateway(fake, **({"timeout_s": 5, "max_retries": 2} | kwargs))


async def step(fake: FakeLLM, **kwargs):
    return await gateway(fake, **kwargs).call_with_tools(
        MESSAGES, [SEARCH], Answer, feature="chatbot"
    )


# ---- one step ------------------------------------------------------------------------------


async def test_tool_calls_go_back_to_the_feature():
    fake = FakeLLM([[("search_opportunities", '{"query": "robotics"}')]])
    result = await step(fake)
    assert result.output is None
    [call] = result.tool_calls
    assert (call.name, call.arguments) == ("search_opportunities", {"query": "robotics"})
    assert call.id


async def test_final_answer_is_validated_into_the_schema():
    result = await step(FakeLLM([VALID]))
    assert result.tool_calls == []
    assert result.output == Answer(kind="answer", text="There are two labs.")


async def test_invalid_final_answer_is_retried_with_feedback():
    fake = FakeLLM(['{"kind": "maybe", "text": "?"}', VALID])
    result = await step(fake)
    assert result.output.kind == "answer"
    assert result.attempts == 2
    assert "schema" in fake.calls[1]["messages"][-1]["content"]


async def test_invalid_final_answers_raise_after_the_last_retry():
    with pytest.raises(AIResponseError):
        await step(FakeLLM(["not json"] * 3), max_retries=2)


async def test_arguments_that_are_not_json_are_kept_raw_for_the_tool():
    """The tool answers invalid arguments as data (#59), so the model can correct the call."""
    result = await step(FakeLLM([[("search_opportunities", "{query: robotics")]]))
    [call] = result.tool_calls
    assert call.arguments is None
    assert call.raw_arguments == "{query: robotics"


async def test_the_backend_gets_the_tool_definitions_and_the_messages():
    fake = FakeLLM([VALID])
    await step(fake)
    assert fake.calls[0]["tools"] == [SEARCH]
    assert fake.calls[0]["messages"] == MESSAGES


async def test_one_timeout_covers_the_step():
    with pytest.raises(AITimeoutError):
        await step(FakeLLM([VALID], delay_s=1.0), timeout_s=0.05)


async def test_usage_is_recorded_for_a_tool_step():
    records = []
    await step(FakeLLM([[("search_opportunities", "{}")]]), on_usage=records.append)
    [usage] = records
    assert (usage.feature, usage.kind, usage.ok) == ("chatbot", "llm", True)


# ---- messages for the next round -------------------------------------------------------------


async def test_the_step_gives_the_messages_for_the_next_round():
    result = await step(FakeLLM([[("search_opportunities", '{"query": "robotics"}')]]))
    [call] = result.tool_calls
    assistant = result.assistant_message
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"][0]["id"] == call.id
    assert assistant["tool_calls"][0]["function"] == {
        "name": "search_opportunities",
        "arguments": '{"query": "robotics"}',
    }
    tool = tool_result_message(call, {"found": False, "results": [], "sources": []})
    assert tool["role"] == "tool"
    assert tool["tool_call_id"] == call.id
    assert json.loads(tool["content"])["found"] is False


def test_a_tool_result_message_keeps_turkish_letters():
    call = ToolCall(id="c1", name="search_opportunities", arguments={}, raw_arguments="{}")
    assert "Görüntü" in tool_result_message(call, {"title": "Görüntü İşleme"})["content"]


# ---- OpenAI-compatible HTTP backend ------------------------------------------------------------


def backend_with(handler) -> OpenAICompatibleChatBackend:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = AISettings.from_env({"LLM_BASE_URL": "http://llm.test/v1", "LLM_MODEL": "m"})
    return OpenAICompatibleChatBackend(settings, client=client)


def tool_call_reply(name: str, arguments: str) -> dict:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_7",
                            "type": "function",
                            "function": {"name": name, "arguments": arguments},
                        }
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 4},
    }


async def test_http_backend_sends_function_tools_and_reads_tool_calls():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=tool_call_reply("search_opportunities", "{}"))

    reply = await backend_with(handler).complete_with_tools(MESSAGES, [SEARCH], Answer)

    assert seen["body"]["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "search_opportunities",
                "description": "Search the open opportunities by keywords.",
                "parameters": SEARCH.input_schema,
            },
        }
    ]
    [raw] = reply.tool_calls
    assert (raw.id, raw.name, raw.arguments) == ("call_7", "search_opportunities", "{}")
    assert (reply.prompt_tokens, reply.completion_tokens) == (11, 4)


async def test_http_backend_asks_for_the_schema_in_the_prompt_instead_of_forcing_it():
    """A forced JSON format would stop the model from calling tools, so the schema goes into
    the system message and the gateway validates the final answer."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=tool_call_reply("search_opportunities", "{}"))

    await backend_with(handler).complete_with_tools(MESSAGES, [SEARCH], Answer)

    assert "response_format" not in seen["body"]
    system = seen["body"]["messages"][0]
    assert system["role"] == "system"
    assert system["content"].startswith("You answer from platform data only.")
    assert '"not_in_data"' in system["content"]


async def test_http_backend_leaves_out_an_empty_tool_list():
    """The chat flow sends no tools in its last round, so the model must answer."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": VALID}}], "usage": {}})

    reply = await backend_with(handler).complete_with_tools(MESSAGES, [], Answer)
    assert "tools" not in seen["body"]
    assert reply.content == VALID


async def test_http_backend_rejects_an_answer_with_neither_text_nor_tool_calls():
    reply = {"choices": [{"message": {"content": None}}], "usage": {}}
    backend = backend_with(lambda request: httpx.Response(200, json=reply))
    with pytest.raises(AIResponseError):
        await backend.complete_with_tools(MESSAGES, [SEARCH], Answer)
