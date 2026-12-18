"""Gherkin steps for eligibility search."""

import asyncio

from pytest_bdd import given, parsers, scenario, then, when

from app.eligibility.rules import Verdict
from app.eligibility.service import EligibilityService, SearchResult


@scenario(
    "features/eligibility_search.feature",
    "US-32 A student sees only eligible opportunities at the selected institution",
)
def test_us32_filtered_eligibility_search():
    pass


@given(
    "a student profile and opportunities with must-have requirements",
    target_fixture="search_service",
)
def student_and_opportunities(eligibility_service: EligibilityService) -> EligibilityService:
    return eligibility_service


@when(
    parsers.parse('the student searches at "{institution}" with eligible only enabled'),
    target_fixture="results",
)
def search_eligible_opportunities(
    search_service: EligibilityService, institution: str
) -> SearchResult:
    return asyncio.run(
        search_service.search("ayse", filters={"institution": institution}, eligible_only=True)
    )


@then(parsers.parse('only "{title}" is listed as eligible'))
def only_eligible_opportunity_is_listed(results: SearchResult, title: str) -> None:
    assert [(result.opportunity.title, result.verdict) for result in results.items] == [
        (title, Verdict.ELIGIBLE)
    ]
