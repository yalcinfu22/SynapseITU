"""Plain pytest acceptance checks for WBS-7.1."""

from app.eligibility.rules import Verdict
from app.eligibility.service import EligibilityService


async def test_us33_unmet_requirement_is_shown_as_the_reason(
    eligibility_service: EligibilityService,
):
    # Given an opportunity whose must-have requirement I do not meet
    # When it appears in my results
    results = await eligibility_service.search("ayse", query="power systems")
    # Then the unmet requirement is shown as its reason
    item = results.items[0]
    assert item.opportunity.id == "msc"
    assert item.verdict is Verdict.NOT_ELIGIBLE
    assert [(r.requirement_id, r.reason) for r in item.unmet] == [("r1", "degree_too_low")]


async def test_fr35_no_result_gives_a_hint(eligibility_service: EligibilityService):
    results = await eligibility_service.search("ayse", query="astrophysics")
    assert results.items == [] and results.hint == "relax_filters"


async def test_fr35_turkish_query_without_turkish_letters(eligibility_service: EligibilityService):
    results = await eligibility_service.search("ayse", query="dogal dil isleme")
    assert results.items[0].opportunity.id == "nlp"
    assert results.items[0].verdict is Verdict.CANNOT_CHECK  # no language data in the profile


async def test_closed_opportunities_are_not_in_the_search(eligibility_service: EligibilityService):
    results = await eligibility_service.search("ayse", query="vision")
    assert "closed" not in [r.opportunity.id for r in results.items]


async def test_scfr37_eligible_pool_for_the_ai_search(eligibility_service: EligibilityService):
    # Given a student and opportunities of which only some are eligible for that student
    # When the AI search requests the student's eligible pool through the interface
    pool = await eligibility_service.eligible_pool("ayse")
    # Then only the eligible opportunities are returned
    assert [e.opportunity.id for e in pool] == ["vision", "robotics"]
    assert all(e.verdict is Verdict.ELIGIBLE for e in pool)
