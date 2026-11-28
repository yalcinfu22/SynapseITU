"""WBS-8.2 service: switch, CV summary, monthly allowance, eligible pool and missing plus.

The decisions D-8.2-00, 01, 06 and 08 are in the decision log of issue #51.
"""

import asyncio

import pytest
from conftest import (
    ELIGIBLE,
    STUDENT,
    SUMMARY,
    BrokenStore,
    ScoringLLM,
    ScriptedEmbedder,
    student_world,
)

from app.ai.errors import AIProviderError
from app.ai_search.ranking import Mode
from app.ai_search.service import Outcome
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


async def test_no_cv_summary_stops_the_search_and_uses_no_reservation(make_search):
    parts = make_search(summary=None)
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.NO_CV_SUMMARY and result.items == []
    assert parts.allowance.reserve_calls == [] and no_ai_call(parts)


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


async def test_an_llm_ranking_settles_the_reservation_once(make_search):
    parts = make_search()
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.OK and result.mode is Mode.LLM
    assert len(parts.allowance.settled) == 1 and parts.allowance.released == []


@pytest.mark.parametrize(
    ("ranker_arguments", "mode"),
    [
        ({"llm": ScoringLLM(fail_ids={"vision"})}, Mode.SIMILARITY),
        (
            {"embedder": ScriptedEmbedder(error=AIProviderError("down", retryable=True))},
            Mode.FULL_TEXT,
        ),
    ],
    ids=["llm-fails", "embedding-fails"],
)
async def test_a_fallback_result_releases_the_reservation(make_search, ranker_arguments, mode):
    parts = make_search(**ranker_arguments)
    result = await parts.search.run(STUDENT, KEY)
    assert result.outcome is Outcome.OK and result.mode is mode
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1


async def test_the_limit_counts_settled_runs_only(make_search):
    parts = make_search(runs_left=1, llm=ScoringLLM(fail_ids={"vision"}))
    assert (await parts.search.run(STUDENT, "request-1")).mode is Mode.SIMILARITY
    parts.llm.fail_ids = set()
    assert (await parts.search.run(STUDENT, "request-2")).mode is Mode.LLM
    assert (await parts.search.run(STUDENT, "request-3")).outcome is Outcome.LIMIT_REACHED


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


async def test_the_results_follow_the_llm_scores_and_have_reasons(make_search):
    parts = make_search(scores={"vision": 40, "nlp": 90})
    result = await parts.search.run(STUDENT, KEY)
    assert ids(result) == ["nlp", "vision"]
    assert [item.reason for item in result.items] == ["Fits nlp.", "Fits vision."]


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


async def test_fallback_results_have_the_missing_plus_requirements_too(make_search):
    parts = make_search(llm=ScoringLLM(fail_ids={"vision"}))
    result = await parts.search.run(STUDENT, KEY)
    by_id = {item.opportunity.id: item for item in result.items}
    assert [r.requirement_id for r in by_id["vision"].missing_plus] == ["p1", "p2"]
    assert by_id["vision"].reason is None


# --- Personal data (NFR-07) ------------------------------------------------------------------


async def test_no_profile_data_goes_to_the_ai_providers(make_search):
    """Only the CV summary and opportunity texts are sent: no student id, no profile field."""
    parts = make_search()
    await parts.search.run(STUDENT, KEY)
    sent = parts.llm.text + "\n".join(t for call in parts.embedder.calls for t in call)
    assert SUMMARY in parts.llm.text
    for personal in (STUDENT, "Marine Biology", "bachelor_student", KEY):
        assert personal not in sent
