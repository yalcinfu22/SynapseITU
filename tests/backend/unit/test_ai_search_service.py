"""WBS-8.2 service: switch, CV summary, monthly allowance, eligible pool and missing plus.

The decisions D-8.2-00, 01, 06 and 08 are in the decision log of issue #51.
"""

import asyncio
from unittest.mock import AsyncMock

import pytest
from ai_search_fakes import (
    ELIGIBLE,
    STUDENT,
    SUMMARY,
    BrokenStore,
    ScoringLLM,
    ScriptedEmbedder,
    student_world,
)

from app.ai.errors import AIProviderError
from app.ai_search.ports import ReservationAlreadyClaimed
from app.ai_search.ranking import Mode
from app.ai_search.service import Outcome
from app.credits.allowance import AllowancePolicy, InMemoryAllowance
from app.eligibility.rules import Status

KEY = "request-1"


def ids(result) -> list[str]:
    return [item.opportunity.id for item in result.items]


def no_ai_call(parts) -> bool:
    return parts.llm.calls == [] and parts.embedder.calls == []


# --- Checks before the search (FR-38, FR-59) -------------------------------------------------


async def test_switch_off_stops_the_search(make_search):
    parts = make_search(switch_on=False)
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.SWITCH_OFF and result.items == []
    assert parts.switch.asked == ["ai_search"]
    assert parts.allowance.reserve_calls == [] and no_ai_call(parts)


async def test_disabling_during_pool_read_releases_allowance_without_provider_calls(make_search):
    parts = make_search()
    read_pool = parts.search.eligibility.eligible_pool

    async def pool(student_id):
        result = await read_pool(student_id)
        parts.switch.on = False
        return result

    parts.search.eligibility.eligible_pool = pool
    assert (await parts.search.run(STUDENT, KEY)).outcome is Outcome.SWITCH_OFF
    assert no_ai_call(parts)
    assert len(parts.allowance.released) == 1 and parts.allowance.settled == []


async def test_disabling_after_embeddings_prevents_llm_and_releases_allowance(make_search):
    class DisablingEmbedder(ScriptedEmbedder):
        async def embed(self, texts):
            batch = await super().embed(texts)
            parts.switch.on = False
            return batch

    parts = make_search(embedder=DisablingEmbedder())
    parts.ranker.switch = parts.switch
    assert (await parts.search.run(STUDENT, KEY)).outcome is Outcome.SWITCH_OFF
    assert parts.embedder.calls and not parts.llm.calls
    assert len(parts.allowance.released) == 1 and parts.allowance.settled == []


async def test_disabling_after_provider_error_prevents_llm_retry(make_search):
    class FailingLLM(ScoringLLM):
        async def complete(self, messages, schema):
            self.calls.append(messages)
            parts.switch.on = False
            raise AIProviderError("retryable", retryable=True)

    parts = make_search(llm=FailingLLM(), max_retries=2)
    parts.ranker.switch = parts.switch
    assert (await parts.search.run(STUDENT, KEY)).outcome is Outcome.SWITCH_OFF
    assert len(parts.llm.calls) == 1
    assert len(parts.allowance.released) == 1 and parts.allowance.settled == []


async def test_limit_reached_starts_no_run(make_search):
    parts = make_search(runs_left=0)
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.LIMIT_REACHED and result.items == []
    assert parts.allowance.reserve_calls == [(STUDENT, "ai_search", KEY)]
    assert no_ai_call(parts)


async def test_an_empty_pool_releases_the_reservation(make_search):
    parts = make_search()
    parts.store._opportunities.clear()
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.EMPTY_POOL and result.items == []
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1
    assert no_ai_call(parts)


# --- A run counts only when the LLM ranking succeeds (FR-59, D-8.2-01) -----------------------


async def test_an_error_in_the_pool_query_releases_the_reservation(make_search):
    opportunities, profile = student_world()
    parts = make_search(store=BrokenStore(opportunities, [profile]))
    with pytest.raises(RuntimeError, match="database is down"):
        await parts.search.run(STUDENT, KEY)
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1


async def test_a_cancelled_search_releases_the_reservation(make_search):
    parts = make_search(llm=ScoringLLM(delay_s=5))
    task = asyncio.create_task(parts.search.run(STUDENT, KEY))
    await parts.llm.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1


# --- Results (FR-38, D-04) -------------------------------------------------------------------


@pytest.mark.parametrize(
    "ranker_arguments",
    [
        {},
        {"llm": ScoringLLM(fail_ids={"vision"})},
        {"embedder": ScriptedEmbedder(error=AIProviderError("down", retryable=True))},
    ],
    ids=["llm", "similarity", "full-text"],
)
async def test_every_mode_returns_only_eligible_opportunities(make_search, ranker_arguments):
    """Not eligible ("msc"), closed and "cannot be checked" opportunities never appear."""
    parts = make_search(**ranker_arguments)
    result = await parts.search.run(STUDENT, KEY)
    assert set(ids(result)) == ELIGIBLE and len(result.items) == 2


async def test_a_result_lists_only_its_missing_plus_requirements(make_search):
    """No must-have gap analysis: "r1" is a must-have, "p3" is a plus that the student has."""
    parts = make_search()
    result = await parts.search.run(STUDENT, KEY)
    by_id = {item.opportunity.id: item for item in result.items}
    assert [(r.requirement_id, r.status) for r in by_id["vision"].missing_plus] == [
        ("p1", Status.NOT_MET),
        ("p2", Status.CANNOT_CHECK),
    ]
    assert by_id["nlp"].missing_plus == []


# --- Personal data (NFR-07) ------------------------------------------------------------------


async def test_no_profile_data_goes_to_the_ai_providers(make_search):
    """Only the CV summary and opportunity texts are sent: no student id, no profile field."""
    parts = make_search()
    await parts.search.run(STUDENT, KEY)
    sent = parts.llm.text + "\n".join(t for call in parts.embedder.calls for t in call)
    assert SUMMARY in parts.llm.text
    for personal in (STUDENT, "Marine Biology", "bachelor_student", KEY):
        assert personal not in sent


# --- One settle for an LLM ranking, a release for each fallback (FR-59, D-8.2-01) ------------


@pytest.mark.parametrize(
    ("ranker_arguments", "mode", "settled", "released"),
    [
        ({}, Mode.LLM, 1, 0),
        ({"llm": ScoringLLM(fail_ids={"vision"})}, Mode.SIMILARITY, 0, 1),
        (
            {"embedder": ScriptedEmbedder(error=AIProviderError("down", retryable=True))},
            Mode.FULL_TEXT,
            0,
            1,
        ),
    ],
    ids=["llm", "llm-fails", "embedding-fails"],
)
async def test_a_run_counts_only_when_the_llm_ranking_succeeds(
    make_search, ranker_arguments, mode, settled, released
):
    parts = make_search(**ranker_arguments)
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.OK and result.mode is mode
    assert len(parts.allowance.settled) == settled
    assert len(parts.allowance.released) == released


@pytest.mark.parametrize("fallback", [False, True], ids=["settled", "released"])
async def test_only_the_reservation_owner_ranks(make_search, monkeypatch, fallback):
    parts = make_search(llm=ScoringLLM(fail_ids={"vision"}) if fallback else None)
    allowance = InMemoryAllowance(
        AsyncMock(return_value=AllowancePolicy(monthly_limit=1)), AsyncMock(return_value=0)
    )
    parts.search.allowance = allowance
    started = asyncio.Event()
    finish = asyncio.Event()
    rank = parts.ranker.rank

    async def wait_to_rank(summary, opportunities, **options):
        started.set()
        await finish.wait()
        return await rank(summary, opportunities, **options)

    ranking = AsyncMock(side_effect=wait_to_rank)
    monkeypatch.setattr(parts.ranker, "rank", ranking)
    owner = asyncio.create_task(parts.search.run(STUDENT, KEY))
    try:
        await asyncio.wait_for(started.wait(), timeout=2)
        with pytest.raises(ReservationAlreadyClaimed):
            await parts.search.run(STUDENT, KEY)
        ranking.assert_awaited_once()
        assert (await allowance.options(STUDENT)).remaining_runs == 0
    finally:
        finish.set()
        result = await owner

    if fallback:
        assert result.mode is Mode.SIMILARITY
        assert (await allowance.options(STUDENT)).remaining_runs == 1
        # An explicit retry is allowed after the owner releases its reservation.
        assert (await parts.search.run(STUDENT, KEY)).mode is Mode.SIMILARITY
        assert ranking.await_count == 2
    else:
        assert result.mode is Mode.LLM
        assert (await allowance.options(STUDENT)).remaining_runs == 0
        with pytest.raises(ReservationAlreadyClaimed):
            await parts.search.run(STUDENT, KEY)
        ranking.assert_awaited_once()
