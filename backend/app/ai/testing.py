"""Fakes for unit tests (WBS-14.5). Unit tests never call a real model.

fake = FakeLLM(['{"skills": ["Python"], "interests": []}'])
gateway = LLMGateway(fake)
...
assert fake.calls[0]["messages"][-1]["content"].startswith("Summarize")

embedder = EmbeddingClient(FakeEmbedder())
"""

import asyncio
import hashlib
import math
import random
from collections.abc import Sequence

from pydantic import BaseModel

from app.ai.embeddings import EmbeddingBatch
from app.ai.llm import ChatReply, Message
from app.ai.tools import RawToolCall, ToolSpec


class FakeLLM:
    """Returns the scripted answers in order.

    An answer is the text of the model, an exception to raise, or a list of tool calls as
    ``(name, arguments text)`` pairs::

        FakeLLM([[("search_opportunities", '{"query": "robotics"}')], '{"kind": "answer", ...}'])
    """

    model = "fake-llm"

    def __init__(
        self,
        answers: list[str | Exception | list[tuple[str, str]]],
        *,
        delay_s: float = 0,
        prompt_tokens: int = 10,
        completion_tokens: int = 5,
    ) -> None:
        self.answers = list(answers)
        self.delay_s = delay_s
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.calls: list[dict] = []
        self._tool_call_ids = 0

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply:
        return await self._answer({"messages": list(messages), "schema": schema})

    async def complete_with_tools(
        self, messages: list[Message], tools: Sequence[ToolSpec], schema: type[BaseModel]
    ) -> ChatReply:
        call = {"messages": list(messages), "schema": schema, "tools": list(tools)}
        return await self._answer(call)

    async def _answer(self, call: dict) -> ChatReply:
        self.calls.append(call)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if not self.answers:
            raise AssertionError("FakeLLM has no answer left for this call")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, list):
            return ChatReply("", self.prompt_tokens, self.completion_tokens, self._calls(answer))
        return ChatReply(answer, self.prompt_tokens, self.completion_tokens)

    def _calls(self, pairs: list[tuple[str, str]]) -> tuple[RawToolCall, ...]:
        calls = []
        for name, arguments in pairs:
            self._tool_call_ids += 1
            calls.append(RawToolCall(f"call_{self._tool_call_ids}", name, arguments))
        return tuple(calls)


class FakeEmbedder:
    """Gives every text a fixed pseudo-random vector, so the same text gets the same vector."""

    model = "fake-embedder"

    def __init__(self, *, dimensions: int = 1024, delay_s: float = 0) -> None:
        self.dimensions = dimensions
        self.delay_s = delay_s
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls.append(list(texts))
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        return EmbeddingBatch([self._vector(t) for t in texts], sum(len(t.split()) for t in texts))

    def _vector(self, text: str) -> list[float]:
        rng = random.Random(hashlib.sha256(text.encode()).digest())
        v = [rng.gauss(0, 1) for _ in range(self.dimensions)]
        length = math.sqrt(sum(x * x for x in v))
        return [x / length for x in v]
