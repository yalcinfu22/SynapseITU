"""LLM gateway (WBS-14.5): every LLM call of the platform goes through ``LLMGateway``.

    gateway = build_llm_gateway()
    result = await gateway.call(prompt, CvSummary, feature="cv_summary")
    result.output.skills

The gateway validates the answer against the Pydantic schema (NFR-22), retries invalid answers
and provider errors, stops after one total timeout (NFR-17) and reports the token usage.
A feature catches ``AIError`` and starts its fallback (US-37).

A retry never sends the rejected answer back, because it can hold personal data (#119, NFR-07).
It repeats the original messages and adds safe feedback (``safe_errors``).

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
    "Your previous answer did not match the JSON schema: {error}\n"
    "Answer again with only a JSON object that matches the schema."
)

# Pydantic errors whose message has only values from the schema (limits, allowed values),
# never values from the answer. Other errors with values send only their type code.
SCHEMA_MESSAGES = frozenset(
    {
        "json_invalid",
        "json_type",
        "missing",
        "extra_forbidden",
        "model_type",
        "model_attributes_type",
        "dict_type",
        "list_type",
        "string_type",
        "int_type",
        "int_parsing",
        "int_from_float",
        "float_type",
        "float_parsing",
        "bool_type",
        "bool_parsing",
        "none_required",
        "string_too_short",
        "string_too_long",
        "string_pattern_mismatch",
        "too_short",
        "too_long",
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "multiple_of",
        "finite_number",
        "literal_error",
        "enum",
    }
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
            schema,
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
            schema,
            feature,
        )
        return ToolStep(output, calls, usage)

    async def _run[R](
        self,
        messages: list[Message],
        send: Callable[[list[Message]], Awaitable[ChatReply]],
        parse: Callable[[ChatReply], R],
        schema: type[BaseModel],
        feature: str,
    ) -> tuple[R, Usage]:
        state = {"attempts": 0, "prompt_tokens": 0, "completion_tokens": 0}
        start = time.perf_counter()
        ok = False
        try:
            # One timeout for all attempts together, so a feature never waits longer (NFR-17).
            async with asyncio.timeout(self.timeout_s):
                result = await self._attempts(messages, send, parse, schema, state)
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
        schema: type[BaseModel],
        state: dict[str, int],
    ) -> R:
        last_error: Exception | None = None
        sent = messages
        for _ in range(self.max_retries + 1):
            state["attempts"] += 1
            try:
                reply = await send(sent)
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
                feedback = RETRY_FEEDBACK.format(error=safe_errors(err, schema))
                # The original messages and the feedback, without the rejected answer (#119).
                sent = [*messages, {"role": "user", "content": feedback}]
        if isinstance(last_error, AIProviderError):
            raise last_error
        detail = safe_errors(last_error, schema) if isinstance(last_error, ValidationError) else ""
        raise AIResponseError(f"no valid answer after {state['attempts']} attempts: {detail}")


def safe_errors(err: ValidationError, schema: type[BaseModel]) -> str:
    """The validation errors without values from the answer (#119, NFR-07, NFR-19).

    The path keeps the field names of the schema and list positions; a key written by the
    model becomes ``*``. The message is sent for a schema rule (``SCHEMA_MESSAGES``) or a fixed
    message of the feature (a ``PydanticCustomError`` without values); otherwise only the type.
    """
    fields = _field_names(schema.model_json_schema())
    parts = []
    for e in err.errors(include_url=False, include_input=False):
        path = ".".join(str(p) if isinstance(p, int) or p in fields else "*" for p in e["loc"])
        fixed = e["type"] in SCHEMA_MESSAGES or not e.get("ctx")
        parts.append(f"{path or 'answer'}: {e['msg'] if fixed else e['type']}")
    return "; ".join(parts)


def _field_names(node: Any) -> set[str]:
    """Every property name in a JSON schema, also in nested models."""
    names: set[str] = set()
    if isinstance(node, dict):
        if isinstance(node.get("properties"), dict):
            names |= set(node["properties"])
        for value in node.values():
            names |= _field_names(value)
    elif isinstance(node, list):
        for value in node:
            names |= _field_names(value)
    return names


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
        reply = await self._post(
            {"messages": with_schema_instruction(messages, schema), "tools": function_tools(tools)}
        )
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
