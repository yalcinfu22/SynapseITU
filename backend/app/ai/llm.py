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
import copy
import json
import re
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
    MAX_ARGUMENT_CHARS,
    MAX_TOOL_CALLS,
    SAFE_NAME,
    RawToolCall,
    ToolCall,
    ToolSpec,
    ToolStep,
    UnusableToolCalls,
    check_tool_calls,
    function_tools,
    with_schema_instruction,
)
from app.ai.usage import Usage, UsageSink, log_usage

# A chat message. Tool steps add "tool_calls" and "tool_call_id" (app.ai.tools).
Message = dict[str, Any]

MAX_CHAT_RESPONSE_BYTES = 1_000_000  # an answer with text or tool calls is far smaller

RETRY_FEEDBACK = (
    "Your previous answer did not match the JSON schema: {error}\n"
    "Answer again with only a JSON object that matches the schema."
)

# Pydantic errors whose message has only values from the schema (limits, allowed values),
# never values from the answer. Every other error sends only its type code (#92 review).
ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")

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
        self,
        prompt: str,
        schema: type[T],
        *,
        feature: str,
        system: str | None = None,
        include_retry_feedback: bool = True,
        before_attempt: Callable[[], Awaitable[bool]] | None = None,
        after_attempt: Callable[[], Awaitable[None]] | None = None,
    ) -> LLMResult[T]:
        messages: list[Message] = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        output, usage = await self._run(
            messages,
            lambda m: self.backend.complete(m, schema),
            lambda reply: schema.model_validate_json(reply.content),
            schema,
            feature,
            include_retry_feedback=include_retry_feedback,
            before_attempt=before_attempt,
            after_attempt=after_attempt,
        )
        return LLMResult(output, usage)

    async def call_with_tools[T: BaseModel](
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        schema: type[T],
        *,
        feature: str,
        before_attempt: Callable[[], Awaitable[bool]] | None = None,
    ) -> ToolStep[T]:
        """One step: the tool calls that the model asks for, or its validated final answer."""

        def parse(reply: ChatReply) -> tuple[T | None, list[ToolCall]]:
            if reply.tool_calls:
                check_tool_calls(reply.tool_calls, tools)
                return None, [ToolCall.parse(raw) for raw in reply.tool_calls]
            return schema.model_validate_json(_without_wrapper(reply.content, schema)), []

        (output, calls), usage = await self._run(
            list(messages),
            lambda m: self.backend.complete_with_tools(m, tools, schema),
            parse,
            schema,
            feature,
            before_attempt=before_attempt,
        )
        return ToolStep(output, calls, usage)

    async def _run[R](
        self,
        messages: list[Message],
        send: Callable[[list[Message]], Awaitable[ChatReply]],
        parse: Callable[[ChatReply], R],
        schema: type[BaseModel],
        feature: str,
        *,
        include_retry_feedback: bool = True,
        before_attempt: Callable[[], Awaitable[bool]] | None = None,
        after_attempt: Callable[[], Awaitable[None]] | None = None,
    ) -> tuple[R, Usage]:
        state = {"attempts": 0, "prompt_tokens": 0, "completion_tokens": 0}
        start = time.perf_counter()
        ok = False
        try:
            # One timeout for all attempts together, so a feature never waits longer (NFR-17).
            async with asyncio.timeout(self.timeout_s):
                result = await self._attempts(
                    messages,
                    send,
                    parse,
                    schema,
                    state,
                    include_retry_feedback=include_retry_feedback,
                    before_attempt=before_attempt,
                    after_attempt=after_attempt,
                )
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
        *,
        include_retry_feedback: bool = True,
        before_attempt: Callable[[], Awaitable[bool]] | None = None,
        after_attempt: Callable[[], Awaitable[None]] | None = None,
    ) -> R:
        last_error: Exception | None = None
        sent = messages
        for _ in range(self.max_retries + 1):
            if before_attempt is not None and not await before_attempt():
                raise AIProviderError("AI request admission denied.", retryable=False)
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
            if after_attempt is not None:
                await after_attempt()
            try:
                return parse(reply)
            except ValidationError as err:
                if not include_retry_feedback:
                    last_error = AIResponseError("LLM response failed schema validation")
                    continue
                last_error = err
                feedback = RETRY_FEEDBACK.format(error=safe_errors(err, schema))
                # The original messages and the feedback, without the rejected answer (#119).
                sent = [*messages, {"role": "user", "content": feedback}]
            except UnusableToolCalls as err:
                last_error = err
                sent = [*messages, {"role": "user", "content": err.feedback}]
        if isinstance(last_error, AIProviderError):
            raise last_error
        if isinstance(last_error, ValidationError):
            detail = safe_errors(last_error, schema)
        elif isinstance(last_error, UnusableToolCalls):
            detail = last_error.feedback
        else:
            detail = ""
        raise AIResponseError(f"no valid answer after {state['attempts']} attempts: {detail}")


# Keywords that stand next to "properties" in the schema of the prompt.
SCHEMA_KEYWORDS = {"$defs", "additionalProperties", "description", "required", "title", "type"}


def _without_wrapper(content: str, schema: type[BaseModel]) -> str:
    """The answer in ``{"properties": {answer}}``, or the content as it is.

    A step with tools shows the schema only in the prompt, and a small model can copy its keys:
    "properties", "title", "type". It can also put a field of the answer next to "properties";
    a field inside counts more. With any other key the content stays as it is. The caller
    validates the result as always, so a wrong or a missing field is still refused.
    """
    if "properties" in schema.model_fields:
        return content
    try:
        answer = json.loads(content)
    except (ValueError, RecursionError):
        return content
    if not isinstance(answer, dict) or not isinstance(answer.get("properties"), dict):
        return content
    inner = answer.pop("properties")
    outer = {name: value for name, value in answer.items() if name not in SCHEMA_KEYWORDS}
    return json.dumps(outer | inner) if outer.keys() <= schema.model_fields.keys() else content


def safe_errors(err: ValidationError, schema: type[BaseModel]) -> str:
    """The validation errors without values from the answer (#119, NFR-07, NFR-19).

    The path keeps the field names of the schema and list positions; a key written by the
    model becomes ``*``. A schema rule (``SCHEMA_MESSAGES``) sends Pydantic's message, which
    has only values of the schema. Any other error, also a feature's own check, sends only its
    type code, because its message can be built from values (#92 review). A feature names its
    check with a code such as ``evidence_not_in_summary`` and points to the item by raising
    the error inside that item, so the path says which one; a code that is not a plain name
    is sent as ``invalid``.
    """
    fields = _field_names(schema.model_json_schema())
    parts = []
    for e in err.errors(include_url=False, include_input=False):
        path = ".".join(str(p) if isinstance(p, int) or p in fields else "*" for p in e["loc"])
        if e["type"] in SCHEMA_MESSAGES:
            detail = e["msg"]
        else:
            detail = e["type"] if ERROR_CODE.fullmatch(e["type"]) else "invalid"
        parts.append(f"{path or 'answer'}: {detail}")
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


# Measured on a strict server: it refuses these and accepts minLength, maxLength and minItems.
REFUSED_KEYWORDS = ("minimum", "maximum", "maxItems")


def request_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema that ``complete`` sends with ``strict: true``.

    A strict server refuses an object schema without ``"additionalProperties": false``.
    It also refuses the keywords in ``REFUSED_KEYWORDS``. This function adds the first and
    removes the others in a deep copy. The schema of the model does not change. The sent schema
    only helps the model: the gateway validates every answer with the Pydantic model, so the
    bounds stay checked.
    """
    sent = copy.deepcopy(schema.model_json_schema())
    _adapt(sent)
    return sent


def _adapt(node: Any) -> None:
    """Close the object nodes and remove the bounds, in place, in one schema node and below it."""
    if not isinstance(node, dict):
        return
    for keyword in REFUSED_KEYWORDS:
        node.pop(keyword, None)
    is_object = node.get("type") == "object" or isinstance(node.get("properties"), dict)
    if is_object and "additionalProperties" not in node:
        node["additionalProperties"] = False
    # The keys of these maps are names, not keywords. Only their values are schema nodes.
    for key in ("properties", "$defs"):
        names = node.get(key)
        if isinstance(names, dict):
            for child in names.values():
                _adapt(child)
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        children = node.get(key)
        if isinstance(children, list):
            for child in children:
                _adapt(child)
    # _adapt ignores a value that is not a dict, for example "additionalProperties": false.
    _adapt(node.get("items"))
    _adapt(node.get("additionalProperties"))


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
                    "json_schema": {
                        "name": schema.__name__,
                        "strict": True,
                        "schema": request_schema(schema),
                    },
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
        body: dict[str, Any] = {"model": s.llm_model}
        if s.llm_temperature is not None:  # None leaves the field out (LLM_TEMPERATURE)
            body["temperature"] = s.llm_temperature
        body |= fields
        if s.llm_reasoning_effort:
            body["reasoning_effort"] = s.llm_reasoning_effort
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        data = await post_json(
            self.client,
            url,
            s.llm_api_key,
            body,
            s.llm_timeout_s,
            max_bytes=MAX_CHAT_RESPONSE_BYTES,
        )
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as err:
            raise AIResponseError("the answer has no message") from err
        if not isinstance(message, dict):
            raise AIResponseError("the answer has no message")
        content = message.get("content")
        usage = data.get("usage") or {}
        if not isinstance(usage, dict):
            raise AIResponseError("the usage is not an object")
        return ChatReply(
            content=content if isinstance(content, str) else "",
            prompt_tokens=_count(usage.get("prompt_tokens")),
            completion_tokens=_count(usage.get("completion_tokens")),
            tool_calls=_raw_tool_calls(message.get("tool_calls")),
        )


def _count(value: Any) -> int:
    """A token count: a nonnegative integer, 0 when missing."""
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AIResponseError("the usage has an invalid token count")
    return value


def _raw_tool_calls(items: Any) -> tuple[RawToolCall, ...]:
    """The tool calls of the provider, checked before anything else reads them (#92 review).

    A malformed call fails the step with a sanitized ``AIResponseError``. A call id that is
    missing, unsafe or repeated gets a local id. Too many calls are left to the gateway, which
    asks the model again.
    """
    if items is None:
        return ()
    if not isinstance(items, list):
        raise AIResponseError("the tool calls are not a list")
    if len(items) > 4 * MAX_TOOL_CALLS:
        raise AIResponseError("the answer has too many tool calls")
    calls = []
    seen: set[str] = set()
    for n, item in enumerate(items, start=1):
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict):
            raise AIResponseError("a tool call has no function")
        name = function.get("name")
        if not isinstance(name, str) or not SAFE_NAME.fullmatch(name):
            raise AIResponseError("a tool call has an invalid name")
        arguments = function.get("arguments")
        if arguments is None:
            arguments = "{}"
        elif isinstance(arguments, dict):  # some servers send an object, not text
            arguments = json.dumps(arguments, ensure_ascii=False)
        elif not isinstance(arguments, str):
            raise AIResponseError("a tool call has invalid arguments")
        if len(arguments) > MAX_ARGUMENT_CHARS:
            raise AIResponseError("the arguments of a tool call are too long")
        call_id = item.get("id")
        if not isinstance(call_id, str) or not SAFE_NAME.fullmatch(call_id) or call_id in seen:
            call_id = f"local_call_{n}"
            while call_id in seen:
                call_id += "_"
        seen.add(call_id)
        calls.append(RawToolCall(call_id, name, arguments))
    return tuple(calls)
