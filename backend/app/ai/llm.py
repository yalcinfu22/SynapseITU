"""LLM gateway (WBS-14.5): every LLM call of the platform goes through ``LLMGateway.call``.

    gateway = build_llm_gateway()
    result = await gateway.call(prompt, CvSummary, feature="cv_summary")
    result.output.skills

The gateway validates the answer against the Pydantic schema (NFR-22), retries invalid answers
and provider errors, stops after one total timeout (NFR-17) and reports the token usage.
A feature catches ``AIError`` and starts its fallback (US-37).

A retry never sends the rejected answer back, because it can hold personal data (#119, NFR-07).
It repeats the original messages and adds safe feedback (``safe_errors``).
"""

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.ai.config import AISettings
from app.ai.errors import AIProviderError, AIResponseError, AITimeoutError
from app.ai.http import post_json
from app.ai.usage import Usage, UsageSink, log_usage

Message = dict[str, str]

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


class ChatBackend(Protocol):
    """Sends one chat request. ``OpenAICompatibleChatBackend`` in the app, ``FakeLLM`` in tests."""

    model: str

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply: ...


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
        state = {"attempts": 0, "prompt_tokens": 0, "completion_tokens": 0}
        start = time.perf_counter()
        output: T | None = None
        try:
            # One timeout for all attempts together, so a feature never waits longer (NFR-17).
            async with asyncio.timeout(self.timeout_s):
                output = await self._attempts(messages, schema, state)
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
                ok=output is not None,
            )
            self.on_usage(usage)
        return LLMResult(output, usage)

    async def _attempts[T: BaseModel](
        self, messages: list[Message], schema: type[T], state: dict[str, int]
    ) -> T:
        last_error: Exception | None = None
        sent = messages
        for _ in range(self.max_retries + 1):
            state["attempts"] += 1
            try:
                reply = await self.backend.complete(sent, schema)
            except AIProviderError as err:
                if not err.retryable:
                    raise
                last_error = err
                continue
            state["prompt_tokens"] += reply.prompt_tokens
            state["completion_tokens"] += reply.completion_tokens
            try:
                return schema.model_validate_json(reply.content)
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


class OpenAICompatibleChatBackend:
    """``POST {base_url}/chat/completions`` with a JSON-schema response format."""

    def __init__(self, settings: AISettings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.model = settings.llm_model
        self.client = client or httpx.AsyncClient()

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply:
        s = self.settings
        body: dict[str, Any] = {
            "model": s.llm_model,
            "temperature": 0,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
        }
        if s.llm_reasoning_effort:
            body["reasoning_effort"] = s.llm_reasoning_effort
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        data = await post_json(self.client, url, s.llm_api_key, body, s.llm_timeout_s)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as err:
            raise AIResponseError("the answer has no message") from err
        if not isinstance(content, str) or not content:
            raise AIResponseError("the answer is empty")
        usage = data.get("usage") or {}
        return ChatReply(
            content=content,
            prompt_tokens=usage.get("prompt_tokens") or 0,
            completion_tokens=usage.get("completion_tokens") or 0,
        )
