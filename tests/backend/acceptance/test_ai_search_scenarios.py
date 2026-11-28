"""Acceptance scenarios of the Requirements Specification for WBS-8.2 (US-34, US-37, UC-07).

The Gherkin runner (WBS-15.1) is not in the repository yet, so each scenario is a plain test
with its Given / When / Then steps. SC-FR-42 (discovery section) is a test of the page.
"""

from conftest import ELIGIBLE, STUDENT, ScoringLLM, ScriptedEmbedder

from app.ai_search.ranking import Mode
from app.ai_search.service import Outcome


def ids(result) -> list[str]:
    return [item.opportunity.id for item in result.items]


async def test_us34_only_eligible_opportunities_each_with_a_reason(make_search):
    # Given a student with a CV summary
    parts = make_search(scores={"vision": 90, "nlp": 40})
    # When the student runs the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then only eligible opportunities are returned AND each has a reason
    assert result.outcome is Outcome.OK and result.mode is Mode.LLM
    assert ids(result) == ["vision", "nlp"]
    assert all(item.reason for item in result.items)


async def test_us34_at_most_the_missing_plus_qualifications(make_search):
    # Given an eligible opportunity with one must-have and three plus requirements
    parts = make_search()
    # When the student runs the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then the result lists only the plus requirements that the student does not show
    vision = next(item for item in result.items if item.opportunity.id == "vision")
    assert [r.requirement_id for r in vision.missing_plus] == ["p1", "p2"]


async def test_us37_llm_timeout_gives_the_eligible_list_by_similarity(make_search):
    # Given the LLM call times out
    parts = make_search(llm=ScoringLLM(delay_s=1), llm_timeout_s=0.05)
    # When I run the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then I get the eligible list ranked by embedding similarity
    assert result.outcome is Outcome.OK and result.mode is Mode.SIMILARITY
    assert ids(result) == ["vision", "nlp"]


async def test_uc07_e2_embedding_timeout_gives_the_full_text_search(make_search):
    # Given the embedding API times out
    parts = make_search(embedder=ScriptedEmbedder(delay_s=1), embedding_timeout_s=0.05)
    # When I run the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then I get the eligible pool in full-text order AND the LLM is not called
    assert result.outcome is Outcome.OK and result.mode is Mode.FULL_TEXT
    assert set(ids(result)) == ELIGIBLE
    assert parts.llm.calls == []


async def test_uc07_a1_empty_eligible_pool(make_search):
    # Given a student who is eligible for no opportunity
    parts = make_search()
    parts.store._opportunities[:] = [o for o in parts.store._opportunities if o.id == "msc"]
    # When the student runs the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then the outcome tells the page to show the message with the link to the filtered search
    assert result.outcome is Outcome.EMPTY_POOL and result.items == []


async def test_uc07_a2_monthly_limit_reached(make_search):
    # Given a student whose monthly AI limit is reached
    parts = make_search(runs_left=0)
    # When the student runs the AI search
    result = await parts.search.run(STUDENT, "request-1")
    # Then no run starts AND the outcome tells the page to show the credit options
    assert result.outcome is Outcome.LIMIT_REACHED and result.items == []
    assert parts.llm.calls == [] and parts.embedder.calls == []
