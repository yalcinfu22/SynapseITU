"""Tool calls through the LLM gateway (WBS-10.3 with WBS-14.5; Design Spec 4.5.3 and 5.2).

One step of a tool conversation: the model either asks for tool calls or gives the final answer.

    step = await gateway.call_with_tools(messages, tools.definitions, ChatAnswer, feature="chatbot")
    if step.tool_calls:
        messages.append(step.assistant_message)
        for call in step.tool_calls:
            result = await tools.call(call.name, call.arguments or call.raw_arguments)
            messages.append(tool_result_message(call, result))
    else:
        answer = step.output

The feature runs the tools, so ``app/ai`` depends on no feature. The tool definitions are neutral
(name, description, input schema); the HTTP backend turns them into the provider's form.

The provider is untrusted (#92 review): the gateway gives the feature only calls to offered
tools, at most ``MAX_TOOL_CALLS`` in one step, and the next round gets the parsed arguments,
never the raw text of the model.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from app.ai.usage import Usage

MAX_TOOL_CALLS = 5  # in one step
MAX_ARGUMENT_CHARS = 4000  # the arguments text of one call
SAFE_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")  # tool names and call ids

SCHEMA_INSTRUCTION = (
    "When you do not call a tool, answer with only a JSON object that matches this JSON schema:\n"
)


class ToolSpec(Protocol):
    """A neutral tool definition, for example an item of ``ChatbotTools.definitions``."""

    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def input_schema(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class RawToolCall:
    """A tool call as the provider sent it: the arguments are still text."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the text is not a JSON object
    raw_arguments: str

    @classmethod
    def parse(cls, raw: RawToolCall) -> "ToolCall":
        try:
            arguments = json.loads(raw.arguments, parse_constant=_not_finite)
        except (json.JSONDecodeError, ValueError, RecursionError):
            arguments = None
        if not isinstance(arguments, dict):
            arguments = None
        return cls(raw.id, raw.name, arguments, raw.arguments)


@dataclass(frozen=True)
class ToolStep[T: BaseModel]:
    """The result of one step: tool calls to run, or the validated final answer."""

    output: T | None
    tool_calls: list[ToolCall]
    usage: Usage

    @property
    def attempts(self) -> int:
        return self.usage.attempts

    @property
    def assistant_message(self) -> dict[str, Any]:
        """The model's tool calls as a message, to put before the tool results.

        It has the parsed arguments, or ``{}`` when they are invalid: the raw text of the model
        is not sent again (#119).
        """
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": _arguments_text(call)},
                }
                for call in self.tool_calls
            ],
        }


class UnusableToolCalls(Exception):
    """The model asked for calls that the step does not allow. ``feedback`` is safe to send."""

    def __init__(self, feedback: str) -> None:
        super().__init__(feedback)
        self.feedback = feedback


def check_tool_calls(calls: Sequence[RawToolCall], tools: Sequence[ToolSpec]) -> None:
    """Only offered tools, and not too many calls in one step (#92 review)."""
    offered = {tool.name for tool in tools}
    if not offered:
        raise UnusableToolCalls(
            "Do not call a tool now. Answer with only a JSON object that matches the schema."
        )
    if any(call.name not in offered for call in calls):
        names = ", ".join(sorted(offered))
        raise UnusableToolCalls(
            f"Call only these tools: {names}. Or answer with only the JSON object."
        )
    if len(calls) > MAX_TOOL_CALLS:
        raise UnusableToolCalls(f"Call at most {MAX_TOOL_CALLS} tools at once.")


def _not_finite(constant: str) -> Any:
    raise ValueError(f"{constant} is not valid JSON")


def _arguments_text(call: ToolCall) -> str:
    return json.dumps(call.arguments if call.arguments is not None else {}, ensure_ascii=False)


def tool_result_message(call: ToolCall, result: Any) -> dict[str, Any]:
    """The result of one tool call as a message for the next step."""
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "content": json.dumps(result, ensure_ascii=False),
    }


def function_tools(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    """The neutral definitions in the OpenAI function-calling form (Ollama, vLLM, DeepInfra)."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            },
        }
        for tool in tools
    ]


def with_schema_instruction(
    messages: Sequence[dict[str, Any]], schema: type[BaseModel]
) -> list[dict[str, Any]]:
    """Adds the answer schema to the system message.

    A forced JSON response format would stop the model from writing tool calls, so the schema
    is asked for in the prompt, and the gateway validates the final answer.
    """
    note = SCHEMA_INSTRUCTION + json.dumps(schema.model_json_schema(), ensure_ascii=False)
    messages = list(messages)
    if messages and messages[0].get("role") == "system":
        first = messages[0]
        messages[0] = {**first, "content": f"{first['content']}\n\n{note}"}
    else:
        messages.insert(0, {"role": "system", "content": note})
    return messages
