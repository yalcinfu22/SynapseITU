"""Discovery service orchestration tests (WBS-8.3, FR-40–42)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.ai.errors import AITimeoutError
from app.discovery.ports import (
    DiscoverySummary,
    OpportunityCandidate,
)
from app.discovery.privacy import UnsafeSearchText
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
    embedder = FakeEmbedder()

    switch = ScriptedSwitch([True, True, False])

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
