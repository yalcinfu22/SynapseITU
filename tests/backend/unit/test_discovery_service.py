"""Discovery service orchestration tests (WBS-8.3, FR-40–42)."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from pydantic import ValidationError

from app.ai.config import AISettings
from app.ai.embeddings import (
    EmbeddingClient,
    OpenAICompatibleEmbeddingBackend,
)
from app.ai.errors import AITimeoutError
from app.ai.usage import log_usage
from app.discovery.ports import (
    DiscoverySummary,
    OpportunityCandidate,
)
from app.discovery.privacy import (
    UnsafeSearchText,
    prepare_document,
    prepare_terms,
)
from app.discovery.ranking import rank_discovery, rank_full_text
from app.discovery.service import DiscoveryService

STUDENT_ID = "synthetic-student-001"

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


class FakeSummaries:
    def __init__(self, summary=None):
        self.summary = summary
        self.calls = []

    async def ready(self, student_id):
        self.calls.append(student_id)

        if isinstance(self.summary, Exception):
            raise self.summary

        return self.summary


class FakeInterests:
    def __init__(self, interests=()):
        self.value = interests
        self.calls = []

    async def interests(self, student_id):
        self.calls.append(student_id)

        if isinstance(self.value, Exception):
            raise self.value

        return self.value


class FakeOpportunities:
    def __init__(self, candidates=()):
        self.candidates = candidates
        self.calls = 0

    async def list_candidates(self):
        self.calls += 1

        if isinstance(self.candidates, Exception):
            raise self.candidates

        return self.candidates


class FakeSwitch:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.calls = []

    async def is_on(self, feature):
        self.calls.append(feature)

        if isinstance(self.enabled, Exception):
            raise self.enabled

        return self.enabled


class ScriptedSwitch:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    async def is_on(self, feature):
        self.calls.append(feature)

        return self.answers.pop(0)


class FakeEmbedder:
    def __init__(self, *, error=None):
        self.error = error
        self.calls = []

    async def embed(self, texts, *, kind, feature):
        self.calls.append((list(texts), kind, feature))

        if self.error is not None:
            raise self.error

        return [[1.0, 0.0] for _ in texts]


def make_service(
    *,
    summary=None,
    interests=(),
    candidates=(),
    switch=None,
    embedder=None,
    processing_policy=...,
):
    summaries = FakeSummaries(summary)
    profiles = FakeInterests(interests)
    opportunities = FakeOpportunities(candidates)

    if switch is None:
        switch = FakeSwitch()

    service = DiscoveryService(
        summaries=summaries,
        profiles=profiles,
        opportunities=opportunities,
        switch=switch,
        embedder=embedder,
        processing_policy=(
            FakeProcessingPolicy() if processing_policy is ... else processing_policy
        ),
    )

    return (
        service,
        summaries,
        profiles,
        opportunities,
        switch,
    )


def result_ids(result):
    return [item.opportunity_id for item in result.items]


@pytest.mark.parametrize(
    "operation",
    ["search", "discover_interests"],
)
async def test_disabled_service_performs_no_data_access(operation):
    embedder = FakeEmbedder()

    service, summaries, profiles, opportunities, switch = make_service(
        switch=FakeSwitch(False),
        embedder=embedder,
    )

    result = await getattr(service, operation)(STUDENT_ID)

    assert result.outcome == "switch_off"
    assert result.mode is None
    assert result.items == []

    assert summaries.calls == []
    assert profiles.calls == []
    assert opportunities.calls == 0
    assert embedder.calls == []
    assert switch.calls == ["discovery"]


async def test_cv_search_uses_ready_summary():
    service, summaries, profiles, opportunities, _ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        candidates=[make_candidate()],
    )

    result = await service.search(STUDENT_ID)

    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]

    assert summaries.calls == [STUDENT_ID]
    assert profiles.calls == []
    assert opportunities.calls == 1


async def test_missing_summary_returns_explicit_outcome():
    service, summaries, profiles, opportunities, _ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
    )

    result = await service.search(STUDENT_ID)

    assert result.outcome == "no_cv_summary"
    assert result.mode is None

    assert summaries.calls == [STUDENT_ID]
    assert profiles.calls == []
    assert opportunities.calls == 0


async def test_ready_but_empty_summary_returns_empty():
    embedder = FakeEmbedder()

    service, _, _, opportunities, _ = make_service(
        summary=DiscoverySummary(
            skills=(),
            interests=(),
        ),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    result = await service.search(STUDENT_ID)

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert result.items == []
    assert opportunities.calls == 0
    assert embedder.calls == []


async def test_cv_search_combines_skills_and_interests():
    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        candidates=[
            make_candidate(
                1,
                description="Python programming.",
            ),
            make_candidate(
                2,
                description="Robotics research.",
            ),
            make_candidate(
                3,
                description="Civil engineering.",
            ),
        ],
    )

    result = await service.search(STUDENT_ID)

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


async def test_profile_interests_take_precedence():
    service, summaries, profiles, _, _ = make_service(
        summary=DiscoverySummary(
            skills=("SQL",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[
            make_candidate(
                1,
                description="Python development.",
            ),
            make_candidate(
                2,
                description="Robotics research.",
            ),
        ],
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result_ids(result) == [UUID(int=1)]
    assert profiles.calls == [STUDENT_ID]
    assert summaries.calls == []


async def test_cv_interests_are_used_when_profile_is_empty():
    service, summaries, profiles, _, _ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        candidates=[
            make_candidate(
                1,
                description="Python development.",
            ),
            make_candidate(
                2,
                description="Robotics research.",
            ),
        ],
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result_ids(result) == [UUID(int=2)]
    assert profiles.calls == [STUDENT_ID]
    assert summaries.calls == [STUDENT_ID]


@pytest.mark.parametrize(
    "summary",
    [
        None,
        DiscoverySummary(
            skills=("Python",),
            interests=(),
        ),
        DiscoverySummary(
            skills=(),
            interests=(),
        ),
    ],
)
async def test_absent_interests_return_no_interests(summary):
    embedder = FakeEmbedder()

    service, _, _, opportunities, _ = make_service(
        summary=summary,
        candidates=[make_candidate()],
        embedder=embedder,
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.outcome == "no_interests"
    assert result.mode is None
    assert result.items == []

    assert opportunities.calls == 0
    assert embedder.calls == []


async def test_interest_discovery_includes_closed_and_archived():
    service, *_ = make_service(
        interests=("Python",),
        candidates=[
            make_candidate(1, status="open"),
            make_candidate(2, status="closed"),
            make_candidate(3, status="archived"),
            make_candidate(
                4,
                status="draft",
                published_at=None,
            ),
        ],
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
    ]


async def test_no_matching_interests_returns_empty():
    service, *_ = make_service(
        interests=("Biochemistry",),
        candidates=[make_candidate()],
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert result.items == []


async def test_cv_search_respects_requested_limit():
    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=(),
        ),
        candidates=[make_candidate(index) for index in range(1, 6)],
    )

    result = await service.search(
        STUDENT_ID,
        limit=2,
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


async def test_interest_discovery_uses_default_limit():
    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate(index) for index in range(1, 16)],
    )

    result = await service.discover_interests(STUDENT_ID)

    assert len(result.items) == 10


@pytest.mark.parametrize(
    "limit",
    [0, 21, True, "10"],
)
async def test_invalid_limit_rejected_before_data_access(limit):
    service, summaries, profiles, opportunities, switch = make_service()

    with pytest.raises(ValidationError):
        await service.search(
            STUDENT_ID,
            limit=limit,
        )

    assert summaries.calls == []
    assert profiles.calls == []
    assert opportunities.calls == 0
    assert switch.calls == []


@pytest.mark.parametrize(
    "operation",
    ["search", "discover_interests"],
)
async def test_semantic_matching_uses_shared_ranking(operation):
    embedder = FakeEmbedder()

    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    result = await getattr(service, operation)(STUDENT_ID)

    assert result.outcome == "ok"
    assert result.mode == "similarity"
    assert len(embedder.calls) == 2

    assert all(call[2] == "discovery" for call in embedder.calls)


async def test_provider_timeout_returns_full_text_fallback():
    embedder = FakeEmbedder(error=AITimeoutError("Synthetic timeout"))

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]


async def test_unsafe_summary_rejected_before_candidate_access():
    embedder = FakeEmbedder()

    service, _, _, opportunities, _ = make_service(
        summary=DiscoverySummary(
            skills=("student@example.com",),
            interests=(),
        ),
        embedder=embedder,
    )

    with pytest.raises(UnsafeSearchText):
        await service.search(STUDENT_ID)

    assert opportunities.calls == 0
    assert embedder.calls == []


async def test_unsafe_profile_interests_do_not_trigger_cv_fallback():
    embedder = FakeEmbedder()

    service, summaries, _, opportunities, _ = make_service(
        interests=("student@example.com",),
        summary=DiscoverySummary(
            skills=(),
            interests=("Python",),
        ),
        embedder=embedder,
    )

    with pytest.raises(UnsafeSearchText):
        await service.discover_interests(STUDENT_ID)

    assert summaries.calls == []
    assert opportunities.calls == 0
    assert embedder.calls == []


@pytest.mark.parametrize(
    "operation",
    ["search", "discover_interests"],
)
async def test_switch_off_before_ranking_prevents_dispatch(operation):
    embedder = FakeEmbedder()

    switch = ScriptedSwitch([True, False])

    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    result = await getattr(service, operation)(STUDENT_ID)

    assert result.outcome == "switch_off"
    assert result.mode is None
    assert result.items == []
    assert embedder.calls == []


async def test_switch_off_during_ranking_discards_result():
    switch = FakeSwitch(True)

    class InFlightEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(
                texts,
                kind=kind,
                feature=feature,
            )

            if kind == "document":
                switch.enabled = False

            return vectors

    embedder = InFlightEmbedder()

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.outcome == "switch_off"
    assert result.mode is None
    assert result.items == []
    assert len(embedder.calls) == 2


async def test_switch_is_read_fresh_for_every_request():
    switch = FakeSwitch(True)

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
    )

    first = await service.discover_interests(STUDENT_ID)

    switch.enabled = False

    second = await service.discover_interests(STUDENT_ID)

    assert first.outcome == "ok"
    assert second.outcome == "switch_off"


@pytest.mark.parametrize(
    "value",
    [None, 1, "true"],
)
async def test_invalid_switch_value_fails_closed(value):
    service, summaries, profiles, opportunities, _ = make_service(
        switch=FakeSwitch(value),
    )

    with pytest.raises(ValueError):
        await service.discover_interests(STUDENT_ID)

    assert summaries.calls == []
    assert profiles.calls == []
    assert opportunities.calls == 0


async def test_switch_failure_is_not_empty_result():
    service, *_ = make_service(
        switch=FakeSwitch(RuntimeError("Settings unavailable")),
    )

    with pytest.raises(RuntimeError):
        await service.discover_interests(STUDENT_ID)


async def test_summary_read_failure_is_not_missing_summary():
    service, *_ = make_service(
        summary=RuntimeError("Summary storage unavailable"),
    )

    with pytest.raises(RuntimeError):
        await service.search(STUDENT_ID)


async def test_profile_read_failure_does_not_fallback():
    service, summaries, _, _, _ = make_service(
        interests=RuntimeError("Profile storage unavailable"),
    )

    with pytest.raises(RuntimeError):
        await service.discover_interests(STUDENT_ID)

    assert summaries.calls == []


async def test_opportunity_read_failure_is_not_empty_result():
    service, *_ = make_service(
        interests=("Python",),
        candidates=RuntimeError("Opportunity storage unavailable"),
    )

    with pytest.raises(RuntimeError):
        await service.discover_interests(STUDENT_ID)


async def test_student_identity_never_enters_embedding_payload():
    embedder = FakeEmbedder()

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    await service.discover_interests(STUDENT_ID)

    assert all(STUDENT_ID not in text for texts, _, _ in embedder.calls for text in texts)


@pytest.mark.parametrize(
    "operation",
    ["search", "discover_interests"],
)
@pytest.mark.parametrize(
    "switch_state",
    ["disabled", "invalid", "unavailable"],
)
async def test_fresh_switch_required_before_document_dispatch(
    operation,
    switch_state,
):
    switch = FakeSwitch(True)

    class SwitchChangingEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(
                texts,
                kind=kind,
                feature=feature,
            )

            if kind == "query":
                if switch_state == "disabled":
                    switch.enabled = False
                elif switch_state == "invalid":
                    switch.enabled = None
                else:
                    switch.enabled = RuntimeError("Synthetic settings read failure")

            return vectors

    embedder = SwitchChangingEmbedder()

    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    if switch_state == "disabled":
        result = await getattr(service, operation)(STUDENT_ID)

        assert result.outcome == "switch_off"
        assert result.mode is None
        assert result.items == []

    elif switch_state == "invalid":
        with pytest.raises(
            ValueError,
            match="Invalid Discovery feature-switch value",
        ):
            await getattr(service, operation)(STUDENT_ID)

    else:
        with pytest.raises(
            RuntimeError,
            match="Discovery dispatch authorization unavailable",
        ):
            await getattr(service, operation)(STUDENT_ID)

    # The first request was already dispatched while enabled.
    # A second provider request requires fresh authorization.
    assert [call[1] for call in embedder.calls] == ["query"]
    assert all(call[2] == "discovery" for call in embedder.calls)


@pytest.mark.parametrize(
    "operation",
    ["search", "discover_interests"],
)
async def test_fresh_switch_required_before_query_dispatch(operation):
    switch = ScriptedSwitch([True, True, False])
    embedder = FakeEmbedder()

    service, *_ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    result = await getattr(service, operation)(STUDENT_ID)

    assert result.outcome == "switch_off"
    assert result.mode is None
    assert result.items == []
    assert embedder.calls == []


async def test_dispatch_denial_survives_later_reenable():
    switch = ScriptedSwitch([True, True, True, False, True])
    embedder = FakeEmbedder()

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.outcome == "switch_off"
    assert result.mode is None
    assert result.items == []
    assert [call[1] for call in embedder.calls] == ["query"]
    assert switch.answers == [True]


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("Synthetic settings timeout"),
        AITimeoutError("Synthetic settings AI timeout"),
    ],
)
async def test_dispatch_settings_failure_is_not_provider_fallback(error):
    switch = FakeSwitch(True)

    class SettingsFailureEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(
                texts,
                kind=kind,
                feature=feature,
            )

            if kind == "query":
                switch.enabled = error

            return vectors

    embedder = SettingsFailureEmbedder()

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    with pytest.raises(
        RuntimeError,
        match="Discovery dispatch authorization unavailable",
    ) as raised:
        await service.discover_interests(STUDENT_ID)

    assert raised.value.__cause__ is error
    assert [call[1] for call in embedder.calls] == ["query"]


@pytest.mark.parametrize(
    "check_number, expected_calls",
    [(3, []), (4, ["query"])],
)
async def test_authorization_budget_timeout_fails_closed(monkeypatch, check_number, expected_calls):
    monkeypatch.setattr("app.discovery.service.POLICY_TIMEOUT_S", 0.05)

    class BlockingSwitch(FakeSwitch):
        async def is_on(self, feature):
            self.calls.append(feature)
            if len(self.calls) == check_number:
                await asyncio.Event().wait()
            return True

    switch = BlockingSwitch()
    embedder = FakeEmbedder()
    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        switch=switch,
        embedder=embedder,
    )

    with pytest.raises(
        RuntimeError,
        match="Discovery dispatch authorization unavailable",
    ) as raised:
        await service.discover_interests(STUDENT_ID)

    assert isinstance(raised.value.__cause__, TimeoutError)
    assert [call[1] for call in embedder.calls] == expected_calls


@pytest.mark.parametrize("mode", ["semantic", "lexical"])
async def test_resource_bound_catalogue_rejects_excess(mode):
    candidates = [make_candidate(index) for index in range(1, 130)]
    embedder = FakeEmbedder()

    with pytest.raises(ValueError):
        if mode == "semantic":
            await rank_discovery(
                ("Python",),
                candidates,
                embedder=embedder,
            )
        else:
            rank_full_text(
                ("Python",),
                candidates,
            )

    assert embedder.calls == []


def test_resource_bound_raw_term_before_normalization():
    oversized = "Python" + (" " * 513)

    with pytest.raises(UnsafeSearchText):
        prepare_terms((oversized,))


@pytest.mark.parametrize(
    "field, value",
    [
        ("title", "Python" + (" " * 1025) + "Research"),
        ("institution", "ITU" + (" " * 1025) + "University"),
        ("description", "Python " + ("x" * 8193)),
    ],
)
def test_resource_bound_raw_document_before_normalization(field, value):
    candidate = make_candidate(**{field: value})

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


async def test_resource_bound_document_batches():
    candidates = [make_candidate(index) for index in range(1, 18)]
    embedder = FakeEmbedder()

    result = await rank_discovery(
        ("Python",),
        candidates,
        embedder=embedder,
        limit=20,
    )

    assert result.outcome == "ok"
    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=index) for index in range(1, 18)]

    assert [call[1] for call in embedder.calls] == [
        "query",
        "document",
        "document",
    ]

    document_batches = [texts for texts, kind, _ in embedder.calls if kind == "document"]

    assert [len(batch) for batch in document_batches] == [16, 1]


async def test_resource_bound_oversized_vector_uses_lexical_fallback():
    class OversizedVectorEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            self.calls.append((list(texts), kind, feature))

            return [[1.0] + [0.0] * 4096 for _ in texts]

    embedder = OversizedVectorEmbedder()

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
    )

    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]
    assert [call[1] for call in embedder.calls] == ["query"]


async def test_resource_bound_concurrent_search_admission():
    release = asyncio.Event()
    admitted = asyncio.Event()

    class BlockingEmbedder(FakeEmbedder):
        def __init__(self):
            super().__init__()
            self.query_count = 0

        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(
                texts,
                kind=kind,
                feature=feature,
            )

            if kind == "query":
                self.query_count += 1

                if self.query_count <= 4:
                    if self.query_count == 4:
                        admitted.set()

                    await release.wait()

            return vectors

    embedder = BlockingEmbedder()

    service, _, profiles, opportunities, _ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    tasks = [asyncio.create_task(service.discover_interests(STUDENT_ID)) for _ in range(4)]

    try:
        await asyncio.wait_for(admitted.wait(), timeout=2)

        with pytest.raises(
            RuntimeError,
            match="Discovery capacity",
        ):
            await asyncio.wait_for(
                service.discover_interests(STUDENT_ID),
                timeout=1,
            )

        assert embedder.query_count == 4
        assert len(profiles.calls) == 4
        assert opportunities.calls == 4

    finally:
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)

    # Rejected or finished requests must not permanently
    # consume the service's admission capacity.
    result = await service.discover_interests(STUDENT_ID)
    assert result.outcome == "ok"


@pytest.mark.parametrize("mode", ["semantic", "lexical"])
async def test_resource_bound_catalogue_accepts_boundary(mode):
    candidates = [make_candidate(index) for index in range(128, 0, -1)]
    embedder = FakeEmbedder()
    if mode == "semantic":
        result = await rank_discovery(("Python",), candidates, embedder=embedder, limit=20)
        assert [len(texts) for texts, kind, _ in embedder.calls if kind == "document"] == [16] * 8
    else:
        result = rank_full_text(("Python",), candidates, limit=20)
    assert result_ids(result) == [UUID(int=index) for index in range(1, 21)]


async def test_resource_bound_nonpublic_records_do_not_consume_visible_capacity():
    candidates = [
        make_candidate(index, status="draft", published_at=None) for index in range(1, 130)
    ]
    candidates.append(make_candidate(200))
    result = rank_full_text(("Python",), candidates)
    assert result_ids(result) == [UUID(int=200)]
    assert not result.coverage_degraded


def test_resource_bound_raw_text_boundaries_remain_supported():
    assert prepare_terms(("Python" + " " * 506,)) == ("Python",)
    candidate = make_candidate(
        title="Python" + " " * 1010 + "Research",
        institution="ITU" + " " * 1011 + "University",
        description="x" * 8192,
    )
    assert prepare_document(candidate) == "Python Research\nITU University\n" + "x" * 1000


async def test_resource_bound_maximum_vector_dimension_supported():
    class BoundaryEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            self.calls.append((list(texts), kind, feature))
            return [[1.0] + [0.0] * 4095 for _ in texts]

    embedder = BoundaryEmbedder()
    result = await rank_discovery(("Python",), [make_candidate()], embedder=embedder)
    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=1)]


async def test_resource_bound_later_batch_requires_fresh_switch():
    switch = FakeSwitch(True)

    class DisableAfterBatch(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            result = await super().embed(texts, kind=kind, feature=feature)
            if kind == "document":
                switch.enabled = False
            return result

    embedder = DisableAfterBatch()
    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate(index) for index in range(1, 18)],
        switch=switch,
        embedder=embedder,
    )
    result = await service.discover_interests(STUDENT_ID)
    assert result.outcome == "switch_off"
    assert result.items == []
    assert [kind for _, kind, _ in embedder.calls] == ["query", "document"]
    assert len(embedder.calls[1][0]) == 16


async def test_resource_bound_later_batch_failure_falls_back_to_complete_catalogue():
    class LateFailureEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            result = await super().embed(texts, kind=kind, feature=feature)
            if len(self.calls) == 3:
                raise AITimeoutError("Synthetic later batch failure")
            return result

    embedder = LateFailureEmbedder()
    candidates = [make_candidate(index, description="Robotics research.") for index in range(1, 17)]
    candidates.append(make_candidate(17, description="Python research."))
    result = await rank_discovery(("Python",), candidates, embedder=embedder)
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=17)]
    assert len(embedder.calls) == 3


async def test_resource_bound_admission_shared_and_released_on_cancel(monkeypatch):
    monkeypatch.setattr("app.discovery.service.MAX_CONCURRENT_SEARCHES", 1)
    entered = asyncio.Event()
    release = asyncio.Event()

    class BlockingOnce(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            result = await super().embed(texts, kind=kind, feature=feature)
            if len(self.calls) == 1:
                entered.set()
                await release.wait()
            return result

    embedder = BlockingOnce()
    service, summaries, _, _, _ = make_service(
        summary=DiscoverySummary(skills=("Python",), interests=()),
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )
    task = asyncio.create_task(service.discover_interests(STUDENT_ID))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        with pytest.raises(RuntimeError, match="Discovery capacity"):
            await service.search(STUDENT_ID)
        assert summaries.calls == []
    finally:
        task.cancel()
        release.set()
        await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled()
    result = await service.search(STUDENT_ID)
    assert result.outcome == "ok"


async def test_resource_bound_admission_released_after_failure(monkeypatch):
    monkeypatch.setattr("app.discovery.service.MAX_CONCURRENT_SEARCHES", 1)
    service, _, _, opportunities, _ = make_service(
        interests=("Python",),
        candidates=RuntimeError("Synthetic source unavailable"),
    )
    with pytest.raises(RuntimeError, match="Synthetic source unavailable"):
        await service.discover_interests(STUDENT_ID)
    opportunities.candidates = [make_candidate()]
    result = await service.discover_interests(STUDENT_ID)
    assert result.outcome == "ok"


@pytest.mark.parametrize(
    "mode",
    ["semantic", "lexical", "fallback"],
)
@pytest.mark.parametrize("reverse", [False, True])
async def test_catalogue_isolation_mixed_documents(mode, reverse, caplog):
    marker = "private.marker@example.test"

    candidates = [
        make_candidate(1, description="Python research."),
        make_candidate(
            2,
            description=f"Python contact {marker}",
        ),
        make_candidate(3, description="Python development."),
    ]

    if reverse:
        candidates.reverse()

    embedder = FakeEmbedder(
        error=AITimeoutError("Synthetic timeout") if mode == "fallback" else None
    )

    if mode == "lexical":
        result = rank_full_text(("Python",), candidates)
    else:
        result = await rank_discovery(
            ("Python",),
            candidates,
            embedder=embedder,
        )

    assert result.outcome == "ok"
    assert result.coverage_degraded is True

    expected_mode = "similarity" if mode == "semantic" else "full_text"
    assert result.mode == expected_mode

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=3),
    ]

    assert marker not in result.model_dump_json()
    assert marker not in caplog.text

    assert all(marker not in text for texts, _, _ in embedder.calls for text in texts)

    if mode == "semantic":
        assert [kind for _, kind, _ in embedder.calls] == [
            "query",
            "document",
        ]
        assert len(embedder.calls[1][0]) == 2

    elif mode == "fallback":
        assert [kind for _, kind, _ in embedder.calls] == ["query"]

    else:
        assert embedder.calls == []


@pytest.mark.parametrize("mode", ["lexical", "fallback"])
async def test_catalogue_isolation_degraded_empty_result(mode):
    candidates = [
        make_candidate(1, description="Robotics research."),
        make_candidate(
            2,
            description="Python https://example.test/contact",
        ),
    ]

    embedder = FakeEmbedder(error=AITimeoutError("Synthetic timeout"))

    if mode == "lexical":
        result = rank_full_text(("Python",), candidates)
    else:
        result = await rank_discovery(
            ("Python",),
            candidates,
            embedder=embedder,
        )

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert result.items == []
    assert result.coverage_degraded is True


@pytest.mark.parametrize(
    "mode",
    ["semantic", "lexical", "fallback"],
)
async def test_catalogue_isolation_all_unsafe_remains_unavailable(mode):
    candidates = [
        make_candidate(
            1,
            description="Python private.marker@example.test",
        ),
        make_candidate(
            2,
            description="Python https://example.test/contact",
        ),
    ]

    embedder = FakeEmbedder(
        error=AITimeoutError("Synthetic timeout") if mode == "fallback" else None
    )

    with pytest.raises(UnsafeSearchText) as raised:
        if mode == "lexical":
            rank_full_text(("Python",), candidates)
        else:
            await rank_discovery(
                ("Python",),
                candidates,
                embedder=embedder,
            )

    assert embedder.calls == []
    assert "private.marker@example.test" not in str(raised.value)
    assert "https://example.test/contact" not in str(raised.value)


@pytest.mark.parametrize("reverse", [False, True])
async def test_catalogue_isolation_duplicate_unsafe_ids_still_fail(reverse):
    candidates = [
        make_candidate(1),
        make_candidate(1, description="Contact private.marker@example.test"),
    ]
    if reverse:
        candidates.reverse()
    embedder = FakeEmbedder()
    with pytest.raises(ValueError, match="Duplicate visible opportunity identifiers"):
        await rank_discovery(("Python",), candidates, embedder=embedder)
    assert embedder.calls == []


@pytest.mark.parametrize("with_public", [False, True])
async def test_catalogue_isolation_nonpublic_is_not_degraded(with_public):
    candidates = [
        make_candidate(
            2, status="draft", published_at=None, description="private.marker@example.test"
        )
    ]
    if with_public:
        candidates.append(make_candidate(1))
    embedder = FakeEmbedder()
    result = await rank_discovery(("Python",), candidates, embedder=embedder)
    assert result.coverage_degraded is False
    assert result_ids(result) == ([UUID(int=1)] if with_public else [])
    assert result.outcome == ("ok" if with_public else "empty")
    assert len(embedder.calls) == (2 if with_public else 0)


@pytest.mark.parametrize("mode", ["semantic", "lexical"])
async def test_catalogue_isolation_unexpected_preparation_failure_propagates(monkeypatch, mode):
    def unexpected(candidate):
        raise RuntimeError("Synthetic unexpected preparation failure")

    monkeypatch.setattr("app.discovery.ranking.prepare_document", unexpected)
    embedder = FakeEmbedder()
    with pytest.raises(RuntimeError, match="Synthetic unexpected preparation failure"):
        if mode == "semantic":
            await rank_discovery(("Python",), [make_candidate()], embedder=embedder)
        else:
            rank_full_text(("Python",), [make_candidate()])
    assert embedder.calls == []


async def test_catalogue_isolation_semantic_empty_is_degraded():
    class NoMatchEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            self.calls.append((list(texts), kind, feature))
            return [[1.0, 0.0] if kind == "query" else [0.0, 1.0] for _ in texts]

    result = await rank_discovery(
        ("Chemistry",),  # no document names it: only the similarity decides
        [make_candidate(1), make_candidate(2, description="private.marker@example.test")],
        embedder=NoMatchEmbedder(),
    )
    assert result.outcome == "empty"
    assert result.mode == "similarity"
    assert result.coverage_degraded is True
    assert result.items == []


class FakeProcessingPolicy:
    """Synthetic authorization decisions; not a production adapter."""

    def __init__(self):
        self.source_allowed = True
        self.values_allowed = True
        self.embedding_allowed = True
        self.denied_source = None
        self.source_calls = []
        self.embedding_calls = []

    @staticmethod
    def decision(value):
        if isinstance(value, Exception):
            raise value
        return value

    async def allows_source(self, student_id, *, source, terms):
        self.source_calls.append((student_id, source, terms))

        if source == self.denied_source:
            return False

        if terms is None:
            return self.decision(self.source_allowed)

        return self.decision(self.values_allowed)

    async def allows_embedding(self, student_id, *, source, terms, embedder):
        self.embedding_calls.append((student_id, source, terms, embedder))

        return self.decision(self.embedding_allowed)


def make_authorization_service(*, embedder=None):
    return make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
        processing_policy=None,
    )


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
@pytest.mark.parametrize("semantic", [False, True])
async def test_processing_authorization_missing_policy(operation, semantic):
    embedder = FakeEmbedder() if semantic else None

    service, summaries, profiles, opportunities, _ = make_authorization_service(embedder=embedder)

    with pytest.raises(RuntimeError):
        await getattr(service, operation)(STUDENT_ID)

    assert summaries.calls == []
    assert profiles.calls == []
    assert opportunities.calls == 0

    if embedder is not None:
        assert embedder.calls == []


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
@pytest.mark.parametrize(
    "decision",
    [
        False,
        None,
        RuntimeError("Synthetic authorization failure"),
    ],
)
async def test_processing_authorization_source_denial(operation, decision):
    policy = FakeProcessingPolicy()
    policy.source_allowed = decision

    embedder = FakeEmbedder()
    service, summaries, profiles, opportunities, _ = make_authorization_service(embedder=embedder)

    # Exercise the proposed policy port before implementing it.
    # The old service ignores this attribute, reproducing RED.
    service.processing_policy = policy

    with pytest.raises(RuntimeError):
        await getattr(service, operation)(STUDENT_ID)

    expected_source = "cv_summary" if operation == "search" else "profile_interests"

    assert policy.source_calls == [(STUDENT_ID, expected_source, None)]
    assert policy.embedding_calls == []

    assert summaries.calls == []
    assert profiles.calls == []
    assert opportunities.calls == 0
    assert embedder.calls == []


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
async def test_processing_authorization_values_denied(operation):
    policy = FakeProcessingPolicy()
    policy.values_allowed = False

    embedder = FakeEmbedder()
    service, summaries, profiles, opportunities, _ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy

    with pytest.raises(RuntimeError):
        await getattr(service, operation)(STUDENT_ID)

    expected_source = "cv_summary" if operation == "search" else "profile_interests"

    expected_terms = ("Python", "Robotics") if operation == "search" else ("Python",)

    assert policy.source_calls == [
        (STUDENT_ID, expected_source, None),
        (STUDENT_ID, expected_source, expected_terms),
    ]

    assert summaries.calls == ([STUDENT_ID] if operation == "search" else [])
    assert profiles.calls == ([STUDENT_ID] if operation == "discover_interests" else [])

    assert opportunities.calls == 0
    assert policy.embedding_calls == []
    assert embedder.calls == []


async def test_processing_authorization_cv_fallback_is_separate():
    policy = FakeProcessingPolicy()
    policy.denied_source = "cv_summary"

    embedder = FakeEmbedder()

    service, summaries, profiles, opportunities, _ = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=(),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    service.processing_policy = policy

    with pytest.raises(RuntimeError):
        await service.discover_interests(STUDENT_ID)

    assert profiles.calls == [STUDENT_ID]
    assert summaries.calls == []
    assert opportunities.calls == 0
    assert embedder.calls == []

    assert (STUDENT_ID, "cv_summary", None) in policy.source_calls


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
@pytest.mark.parametrize(
    "decision",
    [
        False,
        None,
        RuntimeError("Synthetic recipient check failure"),
    ],
)
async def test_processing_authorization_embedding_denial(operation, decision):
    policy = FakeProcessingPolicy()
    policy.embedding_allowed = decision

    embedder = FakeEmbedder()
    service, *_ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy

    with pytest.raises(RuntimeError):
        await getattr(service, operation)(STUDENT_ID)

    expected_source = "cv_summary" if operation == "search" else "profile_interests"

    expected_terms = ("Python", "Robotics") if operation == "search" else ("Python",)

    assert policy.embedding_calls == [
        (
            STUDENT_ID,
            expected_source,
            expected_terms,
            embedder,
        )
    ]

    assert embedder.calls == []


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
@pytest.mark.parametrize("revoked", ["source", "recipient"])
async def test_processing_authorization_revoked_after_query(operation, revoked):
    policy = FakeProcessingPolicy()

    class RevokingEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(
                texts,
                kind=kind,
                feature=feature,
            )

            if kind == "query":
                if revoked == "source":
                    policy.source_allowed = False
                    policy.values_allowed = False
                else:
                    policy.embedding_allowed = False

            return vectors

    embedder = RevokingEmbedder()
    service, *_ = make_authorization_service(embedder=embedder)

    service.processing_policy = policy

    with pytest.raises(RuntimeError):
        await getattr(service, operation)(STUDENT_ID)

    # The first call was authorized. No new document
    # request is permitted after authorization is revoked.
    assert [kind for _, kind, _ in embedder.calls] == ["query"]

    assert policy.embedding_calls
    assert all(call[0] == STUDENT_ID and call[3] is embedder for call in policy.embedding_calls)


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
async def test_processing_authorization_disabled_needs_no_policy(operation):
    embedder = FakeEmbedder()
    service, summaries, profiles, opportunities, switch = make_authorization_service(
        embedder=embedder
    )
    switch.enabled = False
    result = await getattr(service, operation)(STUDENT_ID)
    assert result.outcome == "switch_off"
    assert summaries.calls == profiles.calls == embedder.calls == []
    assert opportunities.calls == 0


@pytest.mark.parametrize("decision", [1, "true", None])
async def test_processing_authorization_invalid_value_decisions(decision):
    policy = FakeProcessingPolicy()
    policy.values_allowed = decision
    service, _, _, opportunities, _ = make_authorization_service()
    service.processing_policy = policy
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    assert opportunities.calls == 0


@pytest.mark.parametrize("revoked", ["source", "recipient"])
async def test_processing_authorization_revoked_after_document(revoked):
    policy = FakeProcessingPolicy()

    class RevokingEmbedder(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            vectors = await super().embed(texts, kind=kind, feature=feature)
            if kind == "document":
                if revoked == "source":
                    policy.source_allowed = False
                else:
                    policy.embedding_allowed = False
            return vectors

    embedder = RevokingEmbedder()
    service, *_ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    assert [kind for _, kind, _ in embedder.calls] == ["query", "document"]


@pytest.mark.parametrize("semantic", [False, True])
async def test_processing_authorization_revoked_during_catalogue_read(semantic):
    policy = FakeProcessingPolicy()
    embedder = FakeEmbedder() if semantic else None
    service, *_ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy

    class RevokingCatalogue(FakeOpportunities):
        async def list_candidates(self):
            policy.source_allowed = False
            return await super().list_candidates()

    service.opportunities = RevokingCatalogue([make_candidate()])
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.discover_interests(STUDENT_ID)
    if embedder is not None:
        assert embedder.calls == []


@pytest.mark.parametrize(
    "error", [AITimeoutError("Synthetic policy error"), TimeoutError("Synthetic policy timeout")]
)
async def test_processing_authorization_policy_failure_is_not_ai_fallback(error):
    policy = FakeProcessingPolicy()
    policy.embedding_allowed = error
    embedder = FakeEmbedder()
    service, *_ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    assert embedder.calls == []


async def test_processing_authorization_fallback_checks_revocation(monkeypatch):
    policy = FakeProcessingPolicy()

    class RevokingFailure(FakeEmbedder):
        async def embed(self, texts, *, kind, feature):
            await super().embed(texts, kind=kind, feature=feature)
            policy.source_allowed = False
            raise AITimeoutError("Synthetic provider timeout")

    def forbidden_fallback(*args, **kwargs):
        pytest.fail("Lexical fallback ran despite revoked source authorization.")

    monkeypatch.setattr("app.discovery.ranking._full_text_result", forbidden_fallback)
    embedder = RevokingFailure()
    service, *_ = make_authorization_service(embedder=embedder)
    service.processing_policy = policy
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    assert [kind for _, kind, _ in embedder.calls] == ["query"]


async def test_processing_authorization_cv_fallback_binds_actual_source():
    policy = FakeProcessingPolicy()
    embedder = FakeEmbedder()
    service, *_ = make_service(
        summary=DiscoverySummary(skills=("Python",), interests=("Robotics",)),
        interests=(),
        candidates=[make_candidate()],
        embedder=embedder,
    )
    service.processing_policy = policy
    result = await service.discover_interests(STUDENT_ID)
    assert result.outcome == "ok"
    assert policy.embedding_calls
    assert all(
        call == (STUDENT_ID, "cv_summary", ("Robotics",), embedder)
        for call in policy.embedding_calls
    )
    assert (STUDENT_ID, "profile_interests", ()) in policy.source_calls
    assert (STUDENT_ID, "cv_summary", ("Robotics",)) in policy.source_calls
    assert embedder.calls[0][0] == ["Robotics"]


async def test_processing_authorization_changed_embedder_is_denied():
    replacement = FakeEmbedder()
    original = FakeEmbedder()
    service, *_ = make_authorization_service(embedder=original)

    class ChangingPolicy(FakeProcessingPolicy):
        async def allows_embedding(self, student_id, *, source, terms, embedder):
            service.embedder = replacement
            return True

    service.processing_policy = ChangingPolicy()
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    assert original.calls == replacement.calls == []


async def test_processing_authorization_timeout_releases_admission(monkeypatch):
    monkeypatch.setattr("app.discovery.service.POLICY_TIMEOUT_S", 0.02)
    monkeypatch.setattr("app.discovery.service.MAX_CONCURRENT_SEARCHES", 1)

    class BlockingPolicy(FakeProcessingPolicy):
        async def allows_source(self, student_id, *, source, terms):
            await asyncio.Event().wait()

    service, *_ = make_authorization_service()
    service.processing_policy = BlockingPolicy()
    with pytest.raises(RuntimeError, match="processing authorization unavailable"):
        await service.search(STUDENT_ID)
    service.processing_policy = FakeProcessingPolicy()
    assert (await service.search(STUDENT_ID)).outcome == "ok"


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
@pytest.mark.parametrize(
    "configuration",
    [
        "external_endpoint",
        "hostname_alias",
        "api_key",
        "environment_proxy",
        "redirects",
        "request_hook",
        "custom_usage_sink",
        "unapproved_local_adapter",
    ],
)
async def test_recipient_boundary_unapproved_embedding_configuration(
    operation, configuration, caplog
):
    requests = []
    usage_records = []
    hook_calls = []

    marker = "SyntheticPrivateStudentMarker"
    local_url = "http://127.0.0.1:11434/v1"

    base_url = {
        "external_endpoint": "https://provider.invalid/v1",
        "hostname_alias": "http://localhost:11434/v1",
    }.get(configuration, local_url)

    settings = AISettings(
        embedding_base_url=base_url,
        embedding_model="synthetic-test",
        embedding_api_key=("synthetic-unapproved-key" if configuration == "api_key" else ""),
        embedding_dimensions=2,
        embedding_timeout_s=4,
    )

    def handler(request):
        requests.append(request)

        import json

        payload = json.loads(request.content)

        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "index": index,
                        "embedding": [1.0, 0.0],
                    }
                    for index in range(len(payload["input"]))
                ],
                "usage": {"prompt_tokens": 5},
            },
        )

    async def capture_request(request):
        hook_calls.append(request.content)

    hooks = {"request": [capture_request]} if configuration == "request_hook" else {}

    usage_sink = usage_records.append if configuration == "custom_usage_sink" else log_usage

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=(configuration == "environment_proxy"),
        follow_redirects=(configuration == "redirects"),
        event_hooks=hooks,
    ) as client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=client,
        )

        embedder = EmbeddingClient(
            backend,
            dimensions=2,
            timeout_s=4,
            on_usage=usage_sink,
        )

        policy = FakeProcessingPolicy()

        service, *_ = make_service(
            summary=DiscoverySummary(
                skills=("Python", marker),
                interests=(),
            ),
            interests=("Python", marker),
            candidates=[make_candidate()],
            embedder=embedder,
            processing_policy=policy,
        )

        # A permissive synthetic policy alone cannot
        # establish the actual transport boundary.
        with pytest.raises(RuntimeError):
            await getattr(service, operation)(STUDENT_ID)

        assert requests == []
        assert hook_calls == []
        assert usage_records == []

    assert marker not in caplog.text
    assert STUDENT_ID not in caplog.text


@pytest.fixture(autouse=True)
def permit_synthetic_embedder_only(monkeypatch):
    from app.discovery import service as service_module

    original = service_module.require_local_recipient

    def require_recipient(embedder):
        if isinstance(embedder, FakeEmbedder):
            return
        original(embedder)

    monkeypatch.setattr(service_module, "require_local_recipient", require_recipient)


def local_recipient_settings(**changes):
    from dataclasses import replace

    from app.discovery.recipient import LOCAL_URL

    return replace(AISettings(embedding_base_url=LOCAL_URL), **changes)


def mock_local_recipient(monkeypatch, handler):
    from app.discovery import recipient

    real_client = httpx.AsyncClient
    clients = []

    def owned_client(**kwargs):
        assert kwargs == {"trust_env": False, "follow_redirects": False}
        client = real_client(transport=httpx.MockTransport(handler), **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(recipient.httpx, "AsyncClient", owned_client)
    return clients


def valid_local_response(request):
    import json

    payload = json.loads(request.content)
    return httpx.Response(
        200,
        json={
            "data": [
                {"index": i, "embedding": [1.0] + [0.0] * 1023}
                for i in range(len(payload["input"]))
            ],
            "usage": {"prompt_tokens": 5},
        },
    )


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
async def test_recipient_boundary_approved_payload_and_usage(operation, monkeypatch, caplog):
    import json
    import logging

    from app.ai.embeddings import QUERY_PREFIX
    from app.discovery.recipient import LocalDiscoveryEmbedder

    requests = []
    marker = "SyntheticAuthorizedStudentMarker"

    def handler(request):
        requests.append(request)
        assert request.method == "POST"
        assert str(request.url) == "http://127.0.0.1:11434/v1/embeddings"
        assert "authorization" not in request.headers
        assert "cookie" not in request.headers
        return valid_local_response(request)

    clients = mock_local_recipient(monkeypatch, handler)
    caplog.set_level(logging.INFO, logger="app.ai.usage")
    embedder = LocalDiscoveryEmbedder(local_recipient_settings())
    service, *_ = make_service(
        summary=DiscoverySummary(skills=("Python", marker), interests=()),
        interests=("Python", marker),
        candidates=[make_candidate()],
        embedder=embedder,
    )
    result = await getattr(service, operation)(STUDENT_ID)
    assert result.outcome == "ok"
    assert result.mode == "similarity"
    assert result_ids(result) == [UUID(int=1)]
    assert len(requests) == len(clients) == 2
    assert all(client.is_closed for client in clients)
    payloads = [json.loads(request.content) for request in requests]
    assert payloads == [
        {"model": "qwen3-embedding:0.6b", "input": [QUERY_PREFIX + "Python\n" + marker]},
        {"model": "qwen3-embedding:0.6b", "input": [prepare_document(make_candidate())]},
    ]
    assert STUDENT_ID not in json.dumps(payloads)
    assert marker not in result.model_dump_json()
    assert marker not in caplog.text
    assert STUDENT_ID not in caplog.text
    usage = [record.getMessage() for record in caplog.records if record.name == "app.ai.usage"]
    assert len(usage) == 2
    assert all(
        "feature=discovery kind=embedding model=qwen3-embedding:0.6b" in line for line in usage
    )
    assert all("prompt_tokens=5" in line and "attempts=1" in line for line in usage)


@pytest.mark.parametrize("status", [307, 503])
async def test_recipient_boundary_no_redirect_or_provider_retry(status, monkeypatch, caplog):
    from app.discovery.recipient import LocalDiscoveryEmbedder

    requests = []
    marker = "SyntheticPrivateProviderError"

    def handler(request):
        requests.append(request)
        return httpx.Response(
            status,
            headers={"Location": "https://provider.invalid/v1/embeddings"},
            content=marker.encode(),
        )

    clients = mock_local_recipient(monkeypatch, handler)
    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=LocalDiscoveryEmbedder(local_recipient_settings()),
    )
    result = await service.discover_interests(STUDENT_ID)
    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert len(requests) == len(clients) == 1
    assert clients[0].is_closed
    assert str(requests[0].url) == "http://127.0.0.1:11434/v1/embeddings"
    assert marker not in caplog.text
    assert marker not in result.model_dump_json()


@pytest.mark.parametrize("operation", ["search", "discover_interests"])
async def test_recipient_boundary_configuration_change_stops_next_dispatch(operation, monkeypatch):
    from app.discovery.recipient import DiscoveryRecipientDenied, LocalDiscoveryEmbedder

    requests = []
    embedder = LocalDiscoveryEmbedder(local_recipient_settings())

    def handler(request):
        requests.append(request)
        # Deliberately simulate a violation of frozen configuration invariants.
        object.__setattr__(
            embedder,
            "settings",
            local_recipient_settings(embedding_base_url="https://provider.invalid/v1"),
        )
        return valid_local_response(request)

    clients = mock_local_recipient(monkeypatch, handler)
    service, *_ = make_service(
        summary=DiscoverySummary(skills=("Python",), interests=()),
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )
    with pytest.raises(DiscoveryRecipientDenied, match="recipient unavailable"):
        await getattr(service, operation)(STUDENT_ID)
    assert len(requests) == len(clients) == 1
    assert clients[0].is_closed


@pytest.mark.parametrize(
    "changes",
    [
        {"embedding_base_url": "https://provider.invalid/v1"},
        {"embedding_api_key": "synthetic-key"},
        {"embedding_model": "unapproved-model"},
        {"embedding_dimensions": 2},
        {"embedding_timeout_s": 0},
        {"embedding_timeout_s": float("nan")},
    ],
)
def test_recipient_boundary_constructor_rejects_configuration(changes):
    from app.discovery.recipient import DiscoveryRecipientDenied, LocalDiscoveryEmbedder

    with pytest.raises(DiscoveryRecipientDenied, match="recipient unavailable"):
        LocalDiscoveryEmbedder(local_recipient_settings(**changes))


async def test_recipient_boundary_duck_typed_adapter_is_not_trusted():
    from app.discovery.recipient import DiscoveryRecipientDenied

    calls = []

    class ArbitraryEmbedder:
        async def embed(self, texts, *, kind, feature):
            calls.append(texts)
            return [[1.0, 0.0] for _ in texts]

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=ArbitraryEmbedder(),
    )
    with pytest.raises(DiscoveryRecipientDenied):
        await service.discover_interests(STUDENT_ID)
    assert calls == []


@pytest.mark.parametrize("allowed", [True, False])
async def test_review126_deadline_during_authorization(monkeypatch, allowed):
    from app.ai.testing import FakeEmbedder as SharedFakeEmbedder

    monkeypatch.setattr("app.discovery.ranking.EMBEDDING_TIMEOUT_S", 0.02)

    backend = SharedFakeEmbedder(dimensions=2)
    embedder = EmbeddingClient(backend, dimensions=2)
    checks = []
    fallback_checks = []

    async def authorize():
        checks.append(True)
        if len(checks) == 2:
            await asyncio.sleep(0.06)
            return allowed
        return True

    async def authorize_fallback():
        fallback_checks.append(True)
        return True

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
        before_dispatch=authorize,
        before_fallback=authorize_fallback,
    )

    assert len(backend.calls) == 1
    assert len(checks) == 2

    if allowed:
        assert result.mode == "full_text"
        assert result_ids(result) == [UUID(int=1)]
        assert fallback_checks == [True]
    else:
        assert result.outcome == "switch_off"
        assert fallback_checks == []


async def test_review126_expired_budget_requires_fresh_fallback_permission(
    monkeypatch,
):
    from app.ai.testing import FakeEmbedder as SharedFakeEmbedder

    monkeypatch.setattr("app.discovery.ranking.EMBEDDING_TIMEOUT_S", 0.02)

    backend = SharedFakeEmbedder(dimensions=2)
    embedder = EmbeddingClient(backend, dimensions=2)
    checks = []

    async def authorize():
        checks.append(True)
        if len(checks) == 2:
            await asyncio.sleep(0.06)
        return True

    async def deny_fallback():
        return False

    result = await rank_discovery(
        ("Python",),
        [make_candidate()],
        embedder=embedder,
        before_dispatch=authorize,
        before_fallback=deny_fallback,
    )

    assert result.outcome == "switch_off"
    assert result.items == []
    assert len(backend.calls) == 1


def test_review126_raw_catalogue_budget_is_retained(monkeypatch):
    monkeypatch.setattr("app.discovery.ranking.MAX_RAW_CANDIDATES", 2)
    candidates = [make_candidate(index, status="draft", published_at=None) for index in range(1, 4)]
    with pytest.raises(ValueError, match="catalogue exceeds capacity"):
        rank_full_text(("Python",), candidates)


def test_review126_shared_default_recipient(monkeypatch):
    from app.discovery.recipient import LocalDiscoveryEmbedder

    monkeypatch.delenv(
        "DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS",
        raising=False,
    )
    settings = AISettings.from_env({})
    embedder = LocalDiscoveryEmbedder(settings)
    assert embedder.settings.embedding_base_url == settings.embedding_base_url


@pytest.mark.parametrize(
    "url",
    [
        "http://ollama:11434/v1",
        "http://host.docker.internal:11434/v1",
    ],
)
async def test_review126_configured_docker_recipient(monkeypatch, url):
    import json

    from app.discovery.recipient import LocalDiscoveryEmbedder

    model = "synthetic-approved-model"

    monkeypatch.setenv("EMBEDDING_BASE_URL", url)
    monkeypatch.setenv("EMBEDDING_MODEL", model)
    monkeypatch.setenv("EMBEDDING_API_KEY", "")
    monkeypatch.setenv("EMBEDDING_TIMEOUT_SECONDS", "8")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "1024")
    monkeypatch.setenv(
        "DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS",
        json.dumps([[url, model]]),
    )

    requests = []

    def handler(request):
        requests.append(request)
        assert str(request.url) == url + "/embeddings"
        payload = json.loads(request.content)
        assert payload["model"] == model
        assert "authorization" not in request.headers
        return valid_local_response(request)

    clients = mock_local_recipient(monkeypatch, handler)
    embedder = LocalDiscoveryEmbedder()

    assert embedder.settings.embedding_timeout_s == 8

    service, *_ = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    result = await service.discover_interests(STUDENT_ID)

    assert result.mode == "similarity"
    assert len(requests) == 2
    assert all(client.is_closed for client in clients)


def test_review126_environment_is_not_automatic_recipient_approval(
    monkeypatch,
):
    from app.discovery.recipient import (
        DiscoveryRecipientDenied,
        LocalDiscoveryEmbedder,
    )

    monkeypatch.setenv(
        "EMBEDDING_BASE_URL",
        "https://unapproved.invalid/v1",
    )
    monkeypatch.delenv(
        "DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS",
        raising=False,
    )
    with pytest.raises(DiscoveryRecipientDenied):
        LocalDiscoveryEmbedder()
