"""Discovery outbound provider boundary tests (WBS-8.3, NFR-07)."""

import json
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from app.ai.config import AISettings
from app.ai.embeddings import (
    QUERY_PREFIX,
    EmbeddingClient,
    OpenAICompatibleEmbeddingBackend,
)
from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import UnsafeSearchText
from app.discovery.ranking import rank_discovery

DIMENSIONS = 1024

PRIVATE_MARKER = "synthetic.private@example.test"

PUBLISHED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def candidate(
    index,
    title,
    description,
    *,
    status="open",
    published=True,
):
    return OpportunityCandidate(
        opportunity_id=UUID(int=index),
        title=title,
        institution="Synthetic University",
        description=description,
        status=status,
        published_at=PUBLISHED_AT if published else None,
        deadline=None,
    )


PUBLIC = candidate(
    1,
    "Python Research",
    "Python software development.",
)

PRIVATE_DRAFT = candidate(
    2,
    "Private Draft",
    f"Confidential Python research {PRIVATE_MARKER}",
    status="draft",
    published=False,
)

UNPUBLISHED = candidate(
    3,
    "Unpublished Research",
    "Confidential unpublished Python project.",
    published=False,
)


def valid_response(body):
    vector = [1.0] + [0.0] * (DIMENSIONS - 1)

    return httpx.Response(
        200,
        json={
            "data": [
                {
                    "index": index,
                    "embedding": vector,
                }
                for index in range(len(body["input"]))
            ],
            "usage": {
                "prompt_tokens": 10,
            },
        },
    )


async def run_ranking(
    candidates,
    calls,
    response_factory,
    *,
    terms=("Python",),
):
    def handler(request):
        assert request.method == "POST"

        assert str(request.url) == ("http://127.0.0.1:11434/v1/embeddings")

        assert "Authorization" not in request.headers

        body = json.loads(request.content)

        calls.append(body)

        return response_factory(body)

    settings = AISettings(
        embedding_base_url=("http://127.0.0.1:11434/v1"),
        embedding_model="synthetic-test",
        embedding_api_key="",
        embedding_dimensions=DIMENSIONS,
        embedding_timeout_s=4,
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
        follow_redirects=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=http_client,
        )

        embedder = EmbeddingClient(
            backend,
            dimensions=DIMENSIONS,
            timeout_s=4,
        )

        return await rank_discovery(
            terms,
            candidates,
            embedder=embedder,
        )


@pytest.mark.asyncio
async def test_outbound_payload_excludes_nonpublic_opportunities():
    calls = []

    result = await run_ranking(
        (
            PUBLIC,
            PRIVATE_DRAFT,
            UNPUBLISHED,
        ),
        calls,
        valid_response,
    )

    assert result.outcome == "ok"
    assert result.mode == "similarity"

    assert [item.opportunity_id for item in result.items] == [PUBLIC.opportunity_id]

    assert len(calls) == 2

    query_payload = calls[0]
    document_payload = calls[1]

    assert query_payload["input"] == [QUERY_PREFIX + "Python"]

    assert len(document_payload["input"]) == 1

    document = document_payload["input"][0]

    assert PUBLIC.title in document
    assert PUBLIC.institution in document
    assert PUBLIC.description in document

    serialized = json.dumps(
        calls,
        ensure_ascii=False,
    )

    assert PRIVATE_MARKER not in serialized

    assert PRIVATE_DRAFT.title not in serialized

    assert UNPUBLISHED.title not in serialized

    for opportunity in (
        PUBLIC,
        PRIVATE_DRAFT,
        UNPUBLISHED,
    ):
        assert str(opportunity.opportunity_id) not in serialized

    for payload in calls:
        assert set(payload) == {
            "model",
            "input",
        }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unsafe_source",
    [
        "query",
        "document",
    ],
)
async def test_unsafe_data_is_rejected_before_http_dispatch(
    unsafe_source,
):
    calls = []

    terms = ("Python",)
    candidates = (PUBLIC,)

    if unsafe_source == "query":
        terms = (
            "Python",
            PRIVATE_MARKER,
        )
    else:
        candidates = (
            candidate(
                4,
                "Python Research",
                f"Contact {PRIVATE_MARKER}",
            ),
        )

    with pytest.raises(UnsafeSearchText):
        await run_ranking(
            candidates,
            calls,
            valid_response,
            terms=terms,
        )

    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        "http_503",
        "invalid_json",
        "nonnumeric_vector",
    ],
)
async def test_provider_failure_uses_lexical_fallback(
    failure,
):
    calls = []

    def failing_response(body):
        if failure == "http_503":
            return httpx.Response(
                503,
                json={"error": "Provider unavailable"},
            )

        if failure == "invalid_json":
            return httpx.Response(
                200,
                content=b"Invalid JSON",
                headers={"Content-Type": "application/json"},
            )

        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "index": 0,
                        "embedding": ["not-a-number"] * DIMENSIONS,
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                },
            },
        )

    result = await run_ranking(
        (PUBLIC,),
        calls,
        failing_response,
    )

    assert result.outcome == "ok"
    assert result.mode == "full_text"

    assert [item.opportunity_id for item in result.items] == [PUBLIC.opportunity_id]

    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fallback", [False, True])
async def test_catalogue_isolation_actual_http_payload_excludes_unsafe_document(fallback, caplog):
    calls = []
    rejected = candidate(4, "Rejected synthetic title", f"Contact {PRIVATE_MARKER}")

    def respond(body):
        if fallback and len(calls) == 2:
            return httpx.Response(503, json={"error": "Synthetic unavailable"})
        return valid_response(body)

    result = await run_ranking((PUBLIC, rejected, PRIVATE_DRAFT), calls, respond)
    assert result.outcome == "ok"
    assert result.mode == ("full_text" if fallback else "similarity")
    assert result.coverage_degraded is True
    assert [item.opportunity_id for item in result.items] == [PUBLIC.opportunity_id]
    assert len(calls) == 2
    assert len(calls[1]["input"]) == 1
    assert PUBLIC.title in calls[1]["input"][0]
    for marker in (
        PRIVATE_MARKER,
        rejected.title,
        str(rejected.opportunity_id),
        PRIVATE_DRAFT.title,
    ):
        assert marker not in json.dumps(calls)
        assert marker not in result.model_dump_json()
        assert marker not in caplog.text
    assert "Discovery excluded unsafe visible documents: 1" in caplog.text
