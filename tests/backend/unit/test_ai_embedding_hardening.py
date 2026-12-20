"""Shared embedding response hardening regressions (WBS-14.5, NFR-07)."""

import math

import httpx
import pytest

from app.ai.config import AISettings
from app.ai.embeddings import (
    EmbeddingBatch,
    EmbeddingClient,
    OpenAICompatibleEmbeddingBackend,
)
from app.ai.errors import AIResponseError

PRIVATE_MARKER = "synthetic.private@example.test"


class FixedEmbeddingBackend:
    model = "synthetic-hardening-test"

    def __init__(self, vector):
        self.vector = vector

    async def embed(self, texts):
        return EmbeddingBatch(
            vectors=[self.vector for _ in texts],
            prompt_tokens=7,
        )


@pytest.mark.parametrize(
    "vector",
    [
        [PRIVATE_MARKER, 1.0],
        [True, 1.0],
        [None, 1.0],
        [float("nan"), 1.0],
        [float("inf"), 1.0],
        [float("-inf"), 1.0],
        [10**400, 1.0],
        {"invalid": 1.0},
    ],
    ids=[
        "string",
        "boolean",
        "null",
        "nan",
        "positive-infinity",
        "negative-infinity",
        "oversized-integer",
        "invalid-container",
    ],
)
async def test_invalid_vectors_raise_safe_ai_error(vector):
    usage = []

    client = EmbeddingClient(
        FixedEmbeddingBackend(vector),
        dimensions=2,
        on_usage=usage.append,
    )

    with pytest.raises(AIResponseError) as captured:
        await client.embed(
            ["Synthetic query"],
            kind="query",
            feature="discovery",
        )

    assert PRIVATE_MARKER not in str(captured.value)

    assert len(usage) == 1
    assert usage[0].ok is False
    assert usage[0].attempts == 1
    assert usage[0].prompt_tokens == 7


@pytest.mark.parametrize(
    "magnitude",
    [
        1e308,
        1e-300,
    ],
)
async def test_extreme_finite_vectors_are_normalized(magnitude):
    usage = []

    client = EmbeddingClient(
        FixedEmbeddingBackend([magnitude, magnitude]),
        dimensions=2,
        on_usage=usage.append,
    )

    [vector] = await client.embed(
        ["Synthetic document"],
        kind="document",
        feature="discovery",
    )

    assert all(math.isfinite(value) for value in vector)

    assert vector == pytest.approx(
        [
            1 / math.sqrt(2),
            1 / math.sqrt(2),
        ]
    )

    assert math.hypot(*vector) == pytest.approx(1.0)

    assert len(usage) == 1
    assert usage[0].ok is True


async def test_existing_zero_vector_behavior_is_preserved():
    client = EmbeddingClient(
        FixedEmbeddingBackend([0.0, 0.0]),
        dimensions=2,
    )

    vectors = await client.embed(
        ["Synthetic document"],
        kind="document",
        feature="discovery",
    )

    assert vectors == [[0.0, 0.0]]


@pytest.mark.parametrize(
    "payload",
    [
        f"Invalid JSON {PRIVATE_MARKER}".encode(),
        b"\xff\xfe\x00",
    ],
    ids=[
        "malformed-json",
        "invalid-encoding",
    ],
)
async def test_invalid_provider_json_raises_safe_ai_error(payload):
    usage = []

    def handler(request):
        return httpx.Response(
            200,
            content=payload,
            headers={
                "Content-Type": "application/json",
            },
        )

    settings = AISettings(
        embedding_base_url="http://127.0.0.1:11434/v1",
        embedding_model="synthetic-test",
        embedding_api_key="",
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=http_client,
        )

        client = EmbeddingClient(
            backend,
            dimensions=2,
            on_usage=usage.append,
        )

        with pytest.raises(AIResponseError) as captured:
            await client.embed(
                ["Synthetic query"],
                kind="query",
                feature="discovery",
            )

    assert PRIVATE_MARKER not in str(captured.value)

    assert len(usage) == 1
    assert usage[0].ok is False
    assert usage[0].prompt_tokens == 0


@pytest.mark.parametrize(
    "indices",
    [
        [0, 0],
        [-1, 1],
        [0, 2],
        [False, True],
        [0.0, 1.0],
        ["0", "1"],
    ],
    ids=[
        "duplicate",
        "negative",
        "out-of-range",
        "boolean",
        "float",
        "string",
    ],
)
async def test_invalid_provider_indices_are_rejected(indices):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "index": index,
                        "embedding": [1.0, 0.0],
                    }
                    for index in indices
                ],
                "usage": {
                    "prompt_tokens": 5,
                },
            },
        )

    settings = AISettings(
        embedding_base_url="http://127.0.0.1:11434/v1",
        embedding_model="synthetic-test",
        embedding_api_key="",
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=http_client,
        )

        with pytest.raises(AIResponseError):
            await backend.embed(["First document", "Second document"])


@pytest.mark.parametrize(
    "metadata",
    [
        "invalid",
        ["invalid"],
    ],
    ids=[
        "string-container",
        "list-container",
    ],
)
async def test_invalid_provider_usage_metadata_is_rejected(metadata):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "index": 0,
                        "embedding": [1.0, 0.0],
                    }
                ],
                "usage": metadata,
            },
        )

    settings = AISettings(
        embedding_base_url="http://127.0.0.1:11434/v1",
        embedding_model="synthetic-test",
        embedding_api_key="",
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=http_client,
        )

        with pytest.raises(AIResponseError):
            await backend.embed(["Synthetic document"])


@pytest.mark.parametrize(
    "count, expected",
    [
        (None, 0),
        (3.0, 0),
        (True, 0),
        (-1, 0),
        ("5", 0),
        (3, 3),
    ],
)
async def test_review126_invalid_token_count_preserves_vectors(count, expected):
    usage = []

    def handler(request):
        return httpx.Response(
            200,
            json={
                "data": [{"index": 0, "embedding": [3.0, 4.0]}],
                "usage": {"prompt_tokens": count},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(AISettings(), client=http_client)
        client = EmbeddingClient(
            backend,
            dimensions=2,
            on_usage=usage.append,
        )
        [vector] = await client.embed(
            ["Synthetic document"],
            kind="document",
            feature="discovery",
        )

    assert vector == pytest.approx([0.6, 0.8])
    assert len(usage) == 1
    assert usage[0].ok
    assert usage[0].prompt_tokens == expected
