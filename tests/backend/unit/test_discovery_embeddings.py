"""Discovery semantic ranking and timeout tests (FR-41, NFR-17)."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.ai.embeddings import EmbeddingBatch, EmbeddingClient
from app.ai.errors import (
    AIProviderError,
    AIResponseError,
    AITimeoutError,
)
from app.discovery import ranking
from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import UnsafeSearchText
from app.discovery.ranking import rank_discovery

PUBLISHED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def make_candidate(index=1, **changes):
    values = {
        "opportunity_id": UUID(int=index),
        "title": "Research Assistant",
        "institution": "ITU",
        "description": "Python and robotics.",
        "status": "open",
        "published_at": PUBLISHED_AT,
        "deadline": None,
    }

    values.update(changes)

    return OpportunityCandidate(**values)


class ScriptedEmbedder:
    """Controlled embedding responses without network access."""

    def __init__(self, answers, *, delay=0):
        self.answers = list(answers)
        self.delay = delay
        self.calls = []

    async def embed(self, texts, *, kind, feature):
        self.calls.append((list(texts), kind, feature))

        if self.delay:
            await asyncio.sleep(self.delay)

        answer = self.answers.pop(0)

        if isinstance(answer, BaseException):
            raise answer

        return answer


def result_ids(result):
    return [item.opportunity_id for item in result.items]


async def test_semantic_ranking_orders_by_similarity():
    candidates = [
        make_candidate(1),
        make_candidate(2),
        make_candidate(3),
    ]

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [
                [0.6, 0.8],
                [1.0, 0.0],
                [0.0, 1.0],
            ],
        ]
    )

    result = await rank_discovery(
        ("Chemistry",),  # no document names it: only the similarity decides
        candidates,
        embedder=embedder,
    )

    assert result.outcome == "ok"
    assert result.mode == "similarity"
    assert result_ids(result) == [
        UUID(int=2),
        UUID(int=1),
    ]


async def test_semantic_match_does_not_require_exact_words():
    candidate = make_candidate(description="Autonomous vehicle research.")

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[0.8, 0.6]],
        ]
    )

    result = await rank_discovery(
        ("Robotics",),
        [candidate],
        embedder=embedder,
    )

    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=1)]


async def test_cosine_handles_unnormalized_vectors():
    embedder = ScriptedEmbedder(
        [
            [[10.0, 0.0]],
            [
                [2.0, 0.0],
                [30.0, 40.0],
            ],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [
            make_candidate(1),
            make_candidate(2),
        ],
        embedder=embedder,
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


async def test_low_similarity_results_are_excluded():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [
                [0.3, 0.95],
                [0.0, 1.0],
                [-1.0, 0.0],
            ],
        ]
    )

    result = await rank_discovery(
        ("Chemistry",),  # no document names it: only the similarity decides
        [
            make_candidate(1),
            make_candidate(2),
            make_candidate(3),
        ],
        embedder=embedder,
    )

    assert result.outcome == "empty"
    assert result.mode == "similarity"
    assert result.items == []


async def test_successful_empty_similarity_does_not_fallback():
    candidate = make_candidate(description="Python research.")

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[0.0, 1.0]],
        ]
    )

    result = await rank_discovery(
        ("Chemistry",),  # no document names it: only the similarity decides
        [candidate],
        embedder=embedder,
    )

    assert result.outcome == "empty"
    assert result.mode == "similarity"


async def test_similarity_ties_are_deterministic():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [
                [1.0, 0.0],
                [1.0, 0.0],
            ],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [
            make_candidate(2),
            make_candidate(1),
        ],
        embedder=embedder,
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


async def test_similarity_result_limit_is_respected():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [
                [1.0, 0.0],
                [0.8, 0.6],
                [0.6, 0.8],
            ],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [
            make_candidate(1),
            make_candidate(2),
            make_candidate(3),
        ],
        embedder=embedder,
        limit=2,
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


@pytest.mark.parametrize(
    "status",
    ["open", "closed", "archived"],
)
async def test_similarity_includes_published_statuses(status):
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate(status=status)],
        embedder=embedder,
    )

    assert result.items[0].status == status


async def test_private_candidates_never_reach_embedder():
    private = make_candidate(
        1,
        status="draft",
        published_at=None,
        description="PRIVATE student@example.com",
    )

    public = make_candidate(2)

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [private, public],
        embedder=embedder,
    )

    assert result_ids(result) == [UUID(int=2)]

    assert len(embedder.calls) == 2

    document_texts = embedder.calls[1][0]

    assert len(document_texts) == 1
    assert "PRIVATE" not in document_texts[0]
    assert "student@example.com" not in document_texts[0]


async def test_provider_payload_contains_only_prepared_text():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ]
    )

    await rank_discovery(
        ("Python", "python", "Robotics"),
        [make_candidate()],
        embedder=embedder,
    )

    assert embedder.calls == [
        (
            ["Python\nRobotics"],
            "query",
            "discovery",
        ),
        (
            ["Research Assistant\nITU\nPython and robotics."],
            "document",
            "discovery",
        ),
    ]


async def test_unsafe_query_blocks_all_embedding_calls():
    embedder = ScriptedEmbedder([])

    with pytest.raises(UnsafeSearchText):
        await rank_discovery(
            ("Python", "student@example.com"),
            [make_candidate()],
            embedder=embedder,
        )

    assert embedder.calls == []


async def test_unsafe_document_blocks_all_embedding_calls():
    embedder = ScriptedEmbedder([])

    candidate = make_candidate(description="Contact student@example.com")

    with pytest.raises(UnsafeSearchText):
        await rank_discovery(
            ("Python",),
            [candidate],
            embedder=embedder,
        )

    assert embedder.calls == []


async def test_duplicate_visible_ids_block_embedding():
    embedder = ScriptedEmbedder([])

    with pytest.raises(ValueError):
        await rank_discovery(
            ("Python",),
            [
                make_candidate(1),
                make_candidate(1),
            ],
            embedder=embedder,
        )

    assert embedder.calls == []


async def test_empty_candidate_pool_avoids_provider():
    embedder = ScriptedEmbedder([])

    result = await rank_discovery(
        ("Python",),
        [],
        embedder=embedder,
    )

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert embedder.calls == []


async def test_empty_query_blocks_embedding():
    embedder = ScriptedEmbedder([])

    with pytest.raises(ValueError):
        await rank_discovery(
            (),
            [make_candidate()],
            embedder=embedder,
        )

    assert embedder.calls == []


@pytest.mark.parametrize(
    "limit",
    [0, 21, True, "10"],
)
async def test_invalid_limit_blocks_embedding(limit):
    embedder = ScriptedEmbedder([])

    with pytest.raises(ValidationError):
        await rank_discovery(
            ("Python",),
            [make_candidate()],
            embedder=embedder,
            limit=limit,
        )

    assert embedder.calls == []


@pytest.mark.parametrize(
    "error",
    [
        AITimeoutError("Synthetic timeout"),
        AIResponseError("Synthetic invalid response"),
        AIProviderError(
            "Synthetic provider failure",
            retryable=True,
        ),
        AIProviderError(
            "Synthetic provider failure",
            retryable=False,
        ),
    ],
)
async def test_embedding_errors_trigger_full_text_fallback(error):
    embedder = ScriptedEmbedder([error])

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]


async def test_document_embedding_failure_triggers_fallback():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            AIResponseError("Invalid document vectors"),
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]


async def test_missing_embedder_uses_local_matching():
    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=None,
    )

    assert result.outcome == "ok"
    assert result.mode == "full_text"


async def test_failed_embedding_can_produce_empty_fallback():
    embedder = ScriptedEmbedder([AITimeoutError("Synthetic timeout")])

    result = await rank_discovery(
        ("Biochemistry",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.outcome == "empty"
    assert result.mode == "full_text"


@pytest.mark.parametrize(
    "query_vectors",
    [
        [],
        [[1.0, 0.0], [0.0, 1.0]],
        [[]],
        [[0.0, 0.0]],
        [[float("nan"), 0.0]],
        [[float("inf"), 0.0]],
        [["invalid", 0.0]],
        [[True, 0.0]],
    ],
)
async def test_invalid_query_vectors_trigger_fallback(query_vectors):
    embedder = ScriptedEmbedder(
        [
            query_vectors,
            [[1.0, 0.0]],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.mode == "full_text"
    assert result.outcome == "ok"


@pytest.mark.parametrize(
    "document_vectors",
    [
        [],
        [[1.0, 0.0], [0.0, 1.0]],
        [[1.0]],
        [[0.0, 0.0]],
        [[float("nan"), 0.0]],
        [[float("inf"), 0.0]],
        [["invalid", 0.0]],
        [[True, 0.0]],
    ],
)
async def test_invalid_document_vectors_trigger_fallback(document_vectors):
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            document_vectors,
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.mode == "full_text"
    assert result.outcome == "ok"


def test_embedding_timeout_defaults_to_four_seconds():
    assert ranking.EMBEDDING_TIMEOUT_S == 4.0


async def test_discovery_enforces_its_own_timeout(monkeypatch):
    monkeypatch.setattr(
        ranking,
        "EMBEDDING_TIMEOUT_S",
        0.05,
    )

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ],
        delay=30,
    )

    result = await asyncio.wait_for(
        rank_discovery(
            ("Python",),
            [make_candidate()],
            embedder=embedder,
        ),
        timeout=2,
    )

    assert result.mode == "full_text"
    assert result.outcome == "ok"


async def test_embedding_stages_share_one_time_budget(monkeypatch):
    monkeypatch.setattr(
        ranking,
        "EMBEDDING_TIMEOUT_S",
        0.25,
    )

    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ],
        delay=0.15,
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.mode == "full_text"


async def test_request_cancellation_is_not_swallowed():
    embedder = ScriptedEmbedder([asyncio.CancelledError()])

    with pytest.raises(asyncio.CancelledError):
        await rank_discovery(
            ("Python",),
            [make_candidate()],
            embedder=embedder,
        )


async def test_unexpected_programming_error_is_not_hidden():
    embedder = ScriptedEmbedder([RuntimeError("Unexpected programming error")])

    with pytest.raises(RuntimeError):
        await rank_discovery(
            ("Python",),
            [make_candidate()],
            embedder=embedder,
        )


async def test_personal_query_embeddings_are_not_cached():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
            [[0.0, 1.0]],
            [[0.0, 1.0]],
        ]
    )

    first = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    second = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert first.mode == "similarity"
    assert second.mode == "similarity"

    query_calls = [call for call in embedder.calls if call[1] == "query"]

    assert len(query_calls) == 2


class RecordingBackend:
    """Test the real shared client without an external provider."""

    model = "synthetic-embedding-model"

    def __init__(self):
        self.calls = []

    async def embed(self, texts):
        self.calls.append(list(texts))

        return EmbeddingBatch(
            vectors=[[1.0, 0.0] for _ in texts],
            prompt_tokens=5,
        )


async def test_real_shared_embedding_client_integration():
    backend = RecordingBackend()
    usage = []

    client = EmbeddingClient(
        backend,
        dimensions=2,
        on_usage=usage.append,
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=client,
    )

    assert result.mode == "similarity"
    assert result.outcome == "ok"
    assert len(backend.calls) == 2
    assert backend.calls[0][0].endswith("Python")
    assert len(usage) == 2

    assert all(entry.feature == "discovery" for entry in usage)


async def test_similarity_response_exposes_no_vectors_or_scores():
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[1.0, 0.0]],
        ]
    )

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    data = result.model_dump(mode="json")

    assert set(data) == {"outcome", "mode", "items", "coverage_degraded"}
    assert data["coverage_degraded"] is False

    assert set(data["items"][0]) == {
        "opportunity_id",
        "title",
        "institution",
        "status",
        "deadline",
        "link",
    }


# --- The semantic matches first, then each opportunity that names an interest ---------------
# The similarity of a short Turkish text and an English interest is often under 0.50. A
# document that names an interest, by its English or its Turkish catalogue name, is added
# after the semantic matches. The label stays "similarity" and the embedding calls stay.


async def test_documents_that_name_an_interest_follow_the_semantic_matches():
    candidates = [
        make_candidate(1, title="Assistant", description="Autonomous systems."),
        make_candidate(2, title="Robotics lab", description="Lab work."),
        make_candidate(3, title="Robotics and vision", description="Robotics work."),
        make_candidate(4, title="Welding", description="Metal work."),
        make_candidate(5, title="Robotics helper", description="Robotics and Robotics."),
    ]
    embedder = ScriptedEmbedder(
        [
            [[1.0, 0.0]],
            [[0.8, 0.6], [0.0, 1.0], [0.9, 0.4359], [0.0, 1.0], [0.0, 1.0]],
        ]
    )

    result = await rank_discovery(("Robotics", "Computer vision"), candidates, embedder=embedder)

    # 3 and 1 by similarity; then 3 is not added again; then 2 and 5 by the name, by id.
    # 4 has neither a similarity nor a name.
    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=3), UUID(int=1), UUID(int=2), UUID(int=5)]
    assert [call[1] for call in embedder.calls] == ["query", "document"]
    assert embedder.calls[0][0] == ["Robotics\nComputer vision"]

    second = ScriptedEmbedder([[[1.0, 0.0]], [[0.8, 0.6]] + [[0.0, 1.0]] * 4])
    limited = await rank_discovery(("Robotics",), candidates, embedder=second, limit=2)
    assert len(second.calls) == 2  # the limit adds no call
    assert result_ids(limited) == [UUID(int=1), UUID(int=2)]


async def test_the_turkish_name_of_an_english_interest_finds_a_document():
    candidates = [
        make_candidate(1, title="Bilgisayarlı görü proje asistanı", description="Görüntü işleme."),
        make_candidate(2, title="Veri bilimi stajyeri", description="Veri analizi."),
        make_candidate(3, title="Frontend geliştirici stajı", description="Arayüz."),
    ]
    embedder = ScriptedEmbedder([[[1.0, 0.0]], [[0.0, 1.0]] * 3])

    result = await rank_discovery(
        ("Computer vision", "Data science"), candidates, embedder=embedder
    )

    assert result.outcome == "ok"
    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=1), UUID(int=2)]


async def test_a_denied_or_failed_similarity_step_adds_no_named_document():
    candidates = [make_candidate(1, title="Robotics lab", description="Lab work.")]

    async def denied():
        return False

    switched_off = await rank_discovery(
        ("Robotics",),
        candidates,
        embedder=ScriptedEmbedder([[[1.0, 0.0]]]),
        before_dispatch=denied,
    )
    assert switched_off.outcome == "switch_off" and switched_off.items == []

    failed = await rank_discovery(
        ("Robotics",),
        candidates,
        embedder=ScriptedEmbedder([AIProviderError("down", retryable=False)]),
    )
    assert failed.mode == "full_text" and result_ids(failed) == [UUID(int=1)]


@pytest.mark.parametrize(
    "terms, titles",
    [
        # an English interest and Turkish titles, and the other direction
        (
            ("Computer vision", "Data science"),
            ["Veri bilimi stajyeri", "Bilgisayarlı görü ve veri bilimi asistanı", "Kaynakçı"],
        ),
        (
            ("Bilgisayarlı görü", "Veri bilimi"),
            ["Data science intern", "Computer vision and data science", "Welder"],
        ),
        # two names of one interest in a document count once
        (
            ("Computer vision", "Data science"),
            ["Data science / Veri bilimi", "Computer vision, data science", "Welder"],
        ),
    ],
)
async def test_both_full_text_paths_find_the_other_language(terms, titles):
    candidates = [
        make_candidate(i, title=title, description="Assistant work.")
        for i, title in enumerate(titles, start=1)
    ]
    failing = ScriptedEmbedder([AIProviderError("down", retryable=False)])

    for embedder in (None, failing):
        result = await rank_discovery(terms, candidates, embedder=embedder)

        assert result.mode == "full_text"
        assert result_ids(result) == [UUID(int=2), UUID(int=1)]
