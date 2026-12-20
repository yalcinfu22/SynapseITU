"""Native Messages API adapter; only the opt-in chatbot uses this provider."""

import json
from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import BaseModel

from app.ai.config import AISettings
from app.ai.errors import AIResponseError
from app.ai.http import post_json
from app.ai.llm import MAX_CHAT_RESPONSE_BYTES, ChatReply, Message, _count, _raw_tool_calls
from app.ai.tools import ToolSpec, with_schema_instruction

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def _messages(messages: list[Message]) -> tuple[str, list[dict[str, Any]]]:
    system = []
    turns: list[dict[str, Any]] = []
    for message in messages:
        role = message["role"]
        if role == "system":
            system.append(message["content"])
            continue
        blocks = []
        if role == "tool":
            role = "user"
            blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": message["content"],
                }
            )
        else:
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls", []):
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["function"]["name"],
                        "input": json.loads(call["function"]["arguments"]),
                    }
                )
        if not blocks:
            continue
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        else:
            turns.append({"role": role, "content": blocks})
    return "\n\n".join(system), turns


class AnthropicChatBackend:
    def __init__(self, settings: AISettings, *, client: httpx.AsyncClient):
        self.settings = settings
        self.model = settings.llm_model
        self.client = client

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply:
        return await self.complete_with_tools(messages, [], schema)

    async def complete_with_tools(
        self, messages: list[Message], tools: Sequence[ToolSpec], schema: type[BaseModel]
    ) -> ChatReply:
        system, turns = _messages(with_schema_instruction(messages, schema))
        body = {
            "model": self.model,
            "max_tokens": 2048,
            "system": system,
            "messages": turns,
        }
        if tools:
            body["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                }
                for tool in tools
            ]
        data = await post_json(
            self.client,
            ANTHROPIC_URL,
            "",
            body,
            self.settings.llm_timeout_s,
            max_bytes=MAX_CHAT_RESPONSE_BYTES,
            extra_headers={
                "x-api-key": self.settings.llm_api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        blocks = data.get("content")
        usage = data.get("usage")
        if not isinstance(blocks, list) or not isinstance(usage, dict):
            raise AIResponseError("Invalid Claude message response")
        texts = []
        calls = []
        for block in blocks:
            if not isinstance(block, dict):
                raise AIResponseError("Invalid Claude content block")
            if block.get("type") == "text":
                if not isinstance(block.get("text"), str):
                    raise AIResponseError("Invalid Claude text block")
                texts.append(block["text"])
            elif block.get("type") == "tool_use":
                if not isinstance(block.get("input"), dict):
                    raise AIResponseError("Invalid Claude tool input")
                calls.append(
                    {
                        "id": block.get("id"),
                        "function": {
                            "name": block.get("name"),
                            "arguments": block["input"],
                        },
                    }
                )
        if not texts and not calls:
            raise AIResponseError("Empty Claude message response")
        return ChatReply(
            "".join(texts),
            _count(usage.get("input_tokens")),
            _count(usage.get("output_tokens")),
            _raw_tool_calls(calls),
        )
