"""LLM gateway (WBS-14.5): every LLM call of the platform goes through ``LLMGateway``.

    gateway = build_llm_gateway()
    result = await gateway.call(prompt, CvSummary, feature="cv_summary")
    result.output.skills

The gateway validates the answer against the Pydantic schema (NFR-22), retries invalid answers
and provider errors, stops after one total timeout (NFR-17) and reports the token usage.
A feature catches ``AIError`` and starts its fallback (US-37).

``call_with_tools`` is one step of a conversation with tools (WBS-10.3); see ``app.ai.tools``.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.ai.config import AISettings
from app.ai.errors import AIProviderError, AIResponseError, AITimeoutError
from app.ai.http import post_json
from app.ai.tools import (
    RawToolCall,
    ToolCall,
    ToolSpec,
    ToolStep,
    function_tools,
    with_schema_instruction,
)
from app.ai.usage import Usage, UsageSink, log_usage

# A chat message. Tool steps add "tool_calls" and "tool_call_id" (app.ai.tools).
Message = dict[str, Any]

RETRY_FEEDBACK = (
    "Your answer does not match the JSON schema: {error}\n"
    "Answer again with only a JSON object that matches the schema."
)


@dataclass(frozen=True)
class ChatReply:
    content: str
    prompt_tokens: int
    completion_tokens: int
    tool_calls: tuple[RawToolCall, ...] = ()


class ChatBackend(Protocol):
    """Sends one chat request. ``OpenAICompatibleChatBackend`` in the app, ``FakeLLM`` in tests."""

    model: str

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply: ...

    async def complete_with_tools(
        self, messages: list[Message], tools: Sequence[ToolSpec], schema: type[BaseModel]
    ) -> ChatReply: ...


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    output: T
    usage: Usage

    @property
    def attempts(self) -> int:
        return self.usage.attempts


class LLMGateway:
    def __init__(
        self,
        backend: ChatBackend,
        *,
        timeout_s: float = 12,
        max_retries: int = 2,
        on_usage: UsageSink = log_usage,
    ) -> None:
        self.backend = backend
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.on_usage = on_usage

    async def call[T: BaseModel](
        self, prompt: str, schema: type[T], *, feature: str, system: str | None = None
    ) -> LLMResult[T]:
        messages: list[Message] = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        output, usage = await self._run(
            messages,
            lambda m: self.backend.complete(m, schema),
            lambda reply: schema.model_validate_json(reply.content),
            feature,
        )
        return LLMResult(output, usage)

    async def call_with_tools[T: BaseModel](
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        schema: type[T],
        *,
        feature: str,
    ) -> ToolStep[T]:
        """One step: the tool calls that the model asks for, or its validated final answer."""

        def parse(reply: ChatReply) -> tuple[T | None, list[ToolCall]]:
            if reply.tool_calls:
                return None, [ToolCall.parse(raw) for raw in reply.tool_calls]
            return schema.model_validate_json(reply.content), []

        (output, calls), usage = await self._run(
            list(messages),
            lambda m: self.backend.complete_with_tools(m, tools, schema),
            parse,
            feature,
        )
        return ToolStep(output, calls, usage)

    async def _run[R](
        self,
        messages: list[Message],
        send: Callable[[list[Message]], Awaitable[ChatReply]],
        parse: Callable[[ChatReply], R],
        feature: str,
    ) -> tuple[R, Usage]:
        state = {"attempts": 0, "prompt_tokens": 0, "completion_tokens": 0}
        start = time.perf_counter()
        ok = False
        try:
            # One timeout for all attempts together, so a feature never waits longer (NFR-17).
            async with asyncio.timeout(self.timeout_s):
                result = await self._attempts(messages, send, parse, state)
            ok = True
        except TimeoutError as err:
            raise AITimeoutError(f"LLM call took longer than {self.timeout_s} s") from err
        finally:
            # Also on failure: failed attempts cost tokens too.
            usage = Usage(
                feature=feature,
                kind="llm",
                model=self.backend.model,
                prompt_tokens=state["prompt_tokens"],
                completion_tokens=state["completion_tokens"],
                attempts=state["attempts"],
                seconds=time.perf_counter() - start,
                ok=ok,
            )
            self.on_usage(usage)
        return result, usage

    async def _attempts[R](
        self,
        messages: list[Message],
        send: Callable[[list[Message]], Awaitable[ChatReply]],
        parse: Callable[[ChatReply], R],
        state: dict[str, int],
    ) -> R:
        last_error: Exception | None = None
        for _ in range(self.max_retries + 1):
            state["attempts"] += 1
            try:
                reply = await send(messages)
            except AIProviderError as err:
                if not err.retryable:
                    raise
                last_error = err
                continue
            state["prompt_tokens"] += reply.prompt_tokens
            state["completion_tokens"] += reply.completion_tokens
            try:
                return parse(reply)
            except ValidationError as err:
                last_error = err
                feedback = RETRY_FEEDBACK.format(error=_short(err))
                messages = [
                    *messages,
                    {"role": "assistant", "content": reply.content},
                    {"role": "user", "content": feedback},
                ]
        if isinstance(last_error, AIProviderError):
            raise last_error
        raise AIResponseError(
            f"no valid answer after {state['attempts']} attempts: {_short(last_error)}"
        )


def _short(err: Exception | None) -> str:
    """Error text without the input values, which can contain CV data (NFR-07)."""
    if isinstance(err, ValidationError):
        return "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in err.errors()
        )
    return str(err)


class OpenAICompatibleChatBackend:
    """``POST {base_url}/chat/completions`` with a JSON-schema response format or with tools."""

    def __init__(self, settings: AISettings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.model = settings.llm_model
        self.client = client or httpx.AsyncClient()

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply:
        reply = await self._post(
            {
                "messages": messages,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
                },
            }
        )
        if not reply.content:
            raise AIResponseError("the answer is empty")
        return reply

    async def complete_with_tools(
        self, messages: list[Message], tools: Sequence[ToolSpec], schema: type[BaseModel]
    ) -> ChatReply:
        # No response format here: a forced JSON format would stop the model from calling tools.
        fields: dict[str, Any] = {"messages": with_schema_instruction(messages, schema)}
        if tools:  # an empty list means "answer now"; some servers refuse "tools": []
            fields["tools"] = function_tools(tools)
        reply = await self._post(fields)
        if not reply.content and not reply.tool_calls:
            raise AIResponseError("the answer has neither text nor tool calls")
        return reply

    async def _post(self, fields: dict[str, Any]) -> ChatReply:
        s = self.settings
        body: dict[str, Any] = {"model": s.llm_model, "temperature": 0, **fields}
        if s.llm_reasoning_effort:
            body["reasoning_effort"] = s.llm_reasoning_effort
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        data = await post_json(self.client, url, s.llm_api_key, body, s.llm_timeout_s)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as err:
            raise AIResponseError("the answer has no message") from err
        if not isinstance(message, dict):
            raise AIResponseError("the answer has no message")
        content = message.get("content")
        usage = data.get("usage") or {}
        return ChatReply(
            content=content if isinstance(content, str) else "",
            prompt_tokens=usage.get("prompt_tokens") or 0,
            completion_tokens=usage.get("completion_tokens") or 0,
            tool_calls=_raw_tool_calls(message.get("tool_calls")),
        )


def _raw_tool_calls(items: Any) -> tuple[RawToolCall, ...]:
    if not isinstance(items, list):
        return ()
    calls = []
    for n, item in enumerate(items):
        try:
            function = item["function"]
            name = function["name"]
        except (KeyError, TypeError) as err:
            raise AIResponseError("a tool call has no function name") from err
        arguments = function.get("arguments") or "{}"
        if not isinstance(arguments, str):  # some servers send an object, not text
            arguments = json.dumps(arguments, ensure_ascii=False)
        calls.append(RawToolCall(item.get("id") or f"call_{n}", name, arguments))
    return tuple(calls)
