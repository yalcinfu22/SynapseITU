"""Hidden opportunities in "Most fitting for me" (WBS-8.2, issue #139).

The AI search takes the eligible pool of WBS-7.1 (FR-37), so a hidden opportunity is out
before the shortlist. The ranker does not know the marks.
"""

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from app.ai_search.api import get_ai_search_service
from app.ai_search.service import Outcome
from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.models import Opportunity, Profile, Requirement
from app.eligibility.service import (
    EligibilityService,
    InMemoryHiddenOpportunities,
    InMemoryStore,
)
from app.main import create_app

TODAY = date(2026, 12, 12)
SUMMARY = "Skills: Python. Interests: laboratory work."
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
ME = str(STUDENT.id)


def positions(n: int, skill: str | None = None) -> list[Opportunity]:
    """Opportunities o00, o01, ...; with ``skill`` each one has that must-have requirement."""
    requirements = (
        [Requirement(id="r1", rule_type="skill", threshold={"skill": skill})] if skill else []
    )
    return [
        Opportunity(
            id=f"o{i:02d}",
            title=f"Position {i:02d}",
            description=f"Work of lab {i:02d}.",
            requirements=requirements,
        )
        for i in range(n)
    ]


def build(make_search, pool: list[Opportunity], **arguments):
    """The AI search of the shared fixture, for ME, with a store of marks."""
    store = InMemoryStore(pool, [Profile(student_id=ME, skills=["Python"])])
    # The first opportunity is the most similar to the summary.
    similarity = {o.title: 0.99 - 0.01 * i for i, o in enumerate(pool)}
    parts = make_search(store=store, similarity=similarity, **arguments)
    parts.marks = InMemoryHiddenOpportunities()
    parts.search.eligibility = EligibilityService(store, today=lambda: TODAY, hidden=parts.marks)
    parts.search.summaries.summaries[ME] = SUMMARY
    return parts


async def test_a_hidden_opportunity_is_out_before_the_shortlist_of_20(make_search):
    parts = build(make_search, positions(22))
    await parts.search.eligibility.hide(ME, "o00")  # the most similar one

    result = await parts.search.run(ME, "request-1")

    assert result.outcome is Outcome.OK and result.hidden_eligible == 0
    sent = sorted(i for batch in parts.llm.batches for i in batch)
    # The place of o00 goes to o20; o21 stays out as number 21.
    assert sent == [f"o{i:02d}" for i in range(1, 21)]
    assert "o00" not in [item.opportunity.id for item in result.items]
    assert "Position 00" not in parts.llm.text
    assert "Position 00" not in "\n".join(parts.embedder.document_texts)


async def test_all_eligible_hidden_gives_the_empty_pool_with_the_count_and_no_run(make_search):
    parts = build(make_search, positions(2))
    await parts.search.eligibility.hide(ME, "o00")
    await parts.search.eligibility.hide(ME, "o01")

    result = await parts.search.run(ME, "request-1")

    assert result.outcome is Outcome.EMPTY_POOL and result.items == []
    assert result.hidden_eligible == 2
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1
    assert parts.allowance.open == set()
    assert parts.llm.calls == [] and parts.embedder.calls == []


async def test_nothing_eligible_and_nothing_hidden_gives_the_count_zero(make_search):
    parts = build(make_search, positions(2, skill="MATLAB"))
    await parts.search.eligibility.hide(ME, "o00")  # hidden, but not eligible

    result = await parts.search.run(ME, "request-1")

    assert result.outcome is Outcome.EMPTY_POOL and result.hidden_eligible == 0
    assert parts.allowance.settled == [] and len(parts.allowance.released) == 1


async def test_the_route_gives_the_count_in_the_body(make_search):
    parts = build(make_search, positions(3))
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    app.dependency_overrides[get_ai_search_service] = lambda: parts.search
    client = TestClient(app, raise_server_exceptions=False)

    ok = client.post("/ai-search/runs", json={"key": str(uuid4())})
    assert ok.status_code == 200, ok.text
    assert ok.json()["outcome"] == "ok" and ok.json()["hidden_eligible"] == 0

    for oid in ("o00", "o01", "o02"):
        await parts.search.eligibility.hide(ME, oid)
    empty = client.post("/ai-search/runs", json={"key": str(uuid4())})

    assert empty.status_code == 200, empty.text
    assert empty.json() == {
        "outcome": "empty_pool",
        "mode": None,
        "items": [],
        "hidden_eligible": 3,
    }
