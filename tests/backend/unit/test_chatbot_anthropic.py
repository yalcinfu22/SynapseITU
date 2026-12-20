import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from app.ai import AISettings, LLMGateway
from app.ai.errors import AIProviderError
from app.ai.tools import tool_result_message
from app.chatbot.anthropic import ANTHROPIC_URL, AnthropicChatBackend


class Answer(BaseModel):
    answer: str


async def test_claude_tool_round_and_validated_answer():
    requests = []

    def handler(request):
        assert str(request.url) == ANTHROPIC_URL
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        requests.append(body)
        blocks = (
            [{"type": "tool_use", "id": "toolu_123", "name": "lookup", "input": {"q": "test"}}]
            if len(requests) == 1
            else [{"type": "text", "text": '{"answer":"Found."}'}]
        )
        return httpx.Response(
            200,
            json={
                "content": blocks,
                "usage": {
                    "input_tokens": 20,
                    "output_tokens": 10,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        backend = AnthropicChatBackend(
            replace(AISettings(), llm_api_key="test-key", llm_model="claude-test"), client=client
        )
        gateway = LLMGateway(backend, max_retries=0)
        messages = [{"role": "system", "content": "Test."}, {"role": "user", "content": "Find."}]
        tool = SimpleNamespace(
            name="lookup",
            description="Lookup synthetic records",
            input_schema={
                "type": "object",
                "properties": {"q": {"type": "string"}},
            },
        )
        first = await gateway.call_with_tools(messages, [tool], Answer, feature="chatbot")
        assert first.tool_calls[0].arguments == {"q": "test"}
        messages.extend(
            [first.assistant_message, tool_result_message(first.tool_calls[0], {"ok": True})]
        )
        final = await gateway.call_with_tools(messages, [], Answer, feature="chatbot")
        assert final.output == Answer(answer="Found.")
        assert final.usage.prompt_tokens == 20
        assert requests[0]["tools"][0]["input_schema"] == tool.input_schema
        assert requests[1]["messages"][-2]["content"][0]["type"] == "tool_use"
        assert requests[1]["messages"][-1]["content"][0]["tool_use_id"] == "toolu_123"
        assert "tools" not in requests[1]


async def test_claude_bad_key_does_not_expose_response():
    def handler(request):
        return httpx.Response(401, text="private response")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        backend = AnthropicChatBackend(AISettings(), client=client)
        with pytest.raises(AIProviderError, match="HTTP 401") as error:
            await backend.complete([{"role": "user", "content": "test"}], Answer)
        assert "private response" not in str(error.value)
        assert not error.value.retryable
