"""Embedding client (WBS-14.5): every embedding of the platform goes through ``EmbeddingClient``.

    client = build_embedding_client()
    [cv_vector] = await client.embed([cv_summary], kind="query", feature="ai_search")
    vectors = await client.embed(opportunity_texts, kind="document", feature="ai_search")

Queries get the instruction prefix of ADR-0002; documents get none. A feature that searches
something else gives its own ``instruction`` (the knowledge search, WBS-10.1). The vectors
are cut to the column size (1024) and normalized to length 1.
"""

import asyncio
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from json import JSONDecodeError
from typing import Literal, Protocol

import httpx

from app.ai.config import AISettings
from app.ai.errors import AIResponseError, AITimeoutError
from app.ai.http import post_json
from app.ai.usage import Usage, UsageSink, log_usage

Kind = Literal["query", "document"]
Vector = list[float]

QUERY_PREFIX = (
    "Instruct: Given a student's CV summary, retrieve matching academic opportunities\nQuery: "
)


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[Vector]
    prompt_tokens: int


class EmbeddingBackend(Protocol):
    """``OpenAICompatibleEmbeddingBackend`` in the app, ``FakeEmbedder`` in tests."""

    model: str

    async def embed(self, texts: list[str]) -> EmbeddingBatch: ...


class EmbeddingClient:
    def __init__(
        self,
        backend: EmbeddingBackend,
        *,
        dimensions: int = 1024,
        timeout_s: float = 4,
        on_usage: UsageSink = log_usage,
    ) -> None:
        self.backend = backend
        self.dimensions = dimensions
        self.timeout_s = timeout_s
        self.on_usage = on_usage

    async def embed(
        self,
        texts: Sequence[str],
        *,
        kind: Kind,
        feature: str,
        instruction: str | None = None,
    ) -> list[Vector]:
        """``instruction`` replaces the default query instruction (what the query retrieves);
        documents never get one."""
        if not texts:
            return []

        if kind == "query":
            prefix = QUERY_PREFIX if instruction is None else f"Instruct: {instruction}\nQuery: "
        else:
            prefix = ""
        start = time.perf_counter()

        batch: EmbeddingBatch | None = None
        vectors: list[Vector] | None = None

        try:
            async with asyncio.timeout(self.timeout_s):
                batch = await self.backend.embed([prefix + t for t in texts])

            vectors = [self._fit(v) for v in batch.vectors]

            return vectors

        except TimeoutError as err:
            raise AITimeoutError(f"embedding call took longer than {self.timeout_s} s") from err

        finally:
            self.on_usage(
                Usage(
                    feature=feature,
                    kind="embedding",
                    model=self.backend.model,
                    prompt_tokens=batch.prompt_tokens if batch else 0,
                    completion_tokens=0,
                    attempts=1,
                    seconds=time.perf_counter() - start,
                    ok=vectors is not None,
                )
            )

    def _fit(self, vector: Vector) -> Vector:
        if not isinstance(vector, list):
            raise AIResponseError("the model returned an invalid embedding vector")

        if len(vector) < self.dimensions:
            raise AIResponseError(
                f"the model returned {len(vector)} dimensions; the column needs {self.dimensions}"
            )

        cut = vector[: self.dimensions]

        # Validate provider-controlled values before arithmetic.
        # Boolean values are not embedding components.
        for component in cut:
            if isinstance(component, bool) or not isinstance(component, (int, float)):
                raise AIResponseError("the embedding contains nonnumeric components")

            try:
                finite = math.isfinite(component)
            except OverflowError:
                finite = False

            if not finite:
                raise AIResponseError("the embedding contains nonfinite components")

        # Scale before normalization to prevent overflow
        # and underflow when squaring finite components.
        scale = max(
            (abs(x) for x in cut),
            default=0.0,
        )

        # Preserve existing shared-client zero-vector behavior.
        # Discovery applies its own zero-vector rejection.
        if scale == 0:
            return cut

        scaled = [x / scale for x in cut]

        length = math.sqrt(sum(x * x for x in scaled))

        return [x / length for x in scaled]


class OpenAICompatibleEmbeddingBackend:
    """``POST {base_url}/embeddings``."""

    def __init__(
        self,
        settings: AISettings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.model = settings.embedding_model
        self.client = client or httpx.AsyncClient()

    async def embed(
        self,
        texts: list[str],
    ) -> EmbeddingBatch:
        s = self.settings

        url = s.embedding_base_url.rstrip("/") + "/embeddings"

        body = {
            "model": s.embedding_model,
            "input": texts,
        }

        try:
            data = await post_json(
                self.client,
                url,
                s.embedding_api_key,
                body,
                s.embedding_timeout_s,
            )
        except (JSONDecodeError, UnicodeDecodeError):
            raise AIResponseError("the embedding provider returned invalid JSON") from None

        if not isinstance(data, dict):
            raise AIResponseError("the embedding provider returned an invalid response")

        items = data.get("data")

        if not isinstance(items, list):
            raise AIResponseError("the answer has no embeddings")

        if len(items) != len(texts):
            raise AIResponseError(f"sent {len(texts)} texts, received {len(items)} vectors")

        # Establish a one-to-one correspondence between requested
        # documents and provider response vectors before ordering.
        indexed_vectors: dict[int, Vector] = {}

        for item in items:
            if not isinstance(item, dict):
                raise AIResponseError("the embedding provider returned an invalid item")

            index = item.get("index")

            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(texts):
                raise AIResponseError("the embedding provider returned an invalid index")

            if index in indexed_vectors:
                raise AIResponseError("the embedding provider returned duplicate indices")

            vector = item.get("embedding")

            if not isinstance(vector, list):
                raise AIResponseError("the model returned an invalid embedding vector")

            indexed_vectors[index] = vector

        vectors = [indexed_vectors[index] for index in range(len(texts))]

        # Missing or null usage metadata remains compatible
        # with providers that do not report token consumption.
        usage = data.get("usage")

        if usage is None:
            usage = {}

        if not isinstance(usage, dict):
            raise AIResponseError("the embedding provider returned invalid usage metadata")

        prompt_tokens = usage.get("prompt_tokens", 0)

        if (
            isinstance(prompt_tokens, bool)
            or not isinstance(prompt_tokens, int)
            or prompt_tokens < 0
        ):
            # Token usage is optional accounting metadata. Do not
            # discard valid vectors because the count is unavailable.
            prompt_tokens = 0

        return EmbeddingBatch(
            vectors=vectors,
            prompt_tokens=prompt_tokens,
        )
