"""Hidden opportunities in the eligibility search and the eligible pool (WBS-7.1, issue #139).

A student marks an opportunity as "not interested". The mark is a filter on the search and
on the eligible pool of the AI search (FR-37). It is not a part of the ranking.
"""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.eligibility.models import Opportunity, Profile, Requirement
from app.eligibility.service import (
    EligibilityService,
    InMemoryHiddenOpportunities,
    InMemoryStore,
    OpportunityNotFound,
)

TODAY = date(2026, 12, 12)
NOON = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
ELIF = "student-elif"
DENIZ = "student-deniz"


def opportunity(oid: str, title: str, skill: str, status: str = "open") -> Opportunity:
    return Opportunity(
        id=oid,
        title=title,
        description=f"Work with {skill}.",
        status=status,
        requirements=[Requirement(id="r1", rule_type="skill", threshold={"skill": skill})],
    )


def opportunities(vision_status: str = "open") -> list[Opportunity]:
    """For the two students, "vision" and "nlp" are eligible and "control" is not."""
    return [
        opportunity("vision", "Vision assistant", "PyTorch", vision_status),
        opportunity("nlp", "NLP intern", "Python"),
        opportunity("control", "Control engineer", "MATLAB"),
        opportunity("draft", "Draft position", "Python", "draft"),
    ]


def profiles() -> list[Profile]:
    return [Profile(student_id=s, skills=["Python", "PyTorch"]) for s in (ELIF, DENIZ)]


class Clock:
    """Each call is one minute later."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> datetime:
        self.calls += 1
        return NOON + timedelta(minutes=self.calls)


def service(hidden=None, vision_status: str = "open") -> EligibilityService:
    return EligibilityService(
        InMemoryStore(opportunities(vision_status), profiles()),
        today=lambda: TODAY,
        hidden=hidden,
    )


@pytest.fixture
def marks() -> InMemoryHiddenOpportunities:
    return InMemoryHiddenOpportunities(now=Clock())


def ids(evaluations) -> list[str]:
    return [e.opportunity.id for e in evaluations]


async def test_the_eligible_pool_leaves_a_hidden_opportunity_out(marks):
    eligibility = service(marks)
    assert ids(await eligibility.eligible_pool(ELIF)) == ["vision", "nlp"]

    await eligibility.hide(ELIF, "vision")

    assert ids(await eligibility.eligible_pool(ELIF)) == ["nlp"]


async def test_the_search_shows_hidden_opportunities_only_on_request(marks):
    eligibility = service(marks)
    await eligibility.hide(ELIF, "vision")

    default = await eligibility.search(ELIF)
    assert ids(default.items) == ["nlp", "control"] and default.hidden_ids == set()

    with_hidden = await eligibility.search(ELIF, include_hidden=True)
    assert ids(with_hidden.items) == ["vision", "nlp", "control"]
    assert with_hidden.hidden_ids == {"vision"}


async def test_hide_and_show_are_idempotent_and_refuse_what_a_student_cannot_see(marks):
    eligibility = service(marks)

    await eligibility.hide(ELIF, "vision")
    first = await marks.marks(ELIF)
    await eligibility.hide(ELIF, "vision")
    assert await marks.marks(ELIF) == first and list(first) == ["vision"]

    await eligibility.show(ELIF, "nlp")  # no mark: no error
    await eligibility.show(ELIF, "vision")
    assert await marks.marks(ELIF) == {}

    for unknown in ("no-such-id", "draft"):
        with pytest.raises(OpportunityNotFound):
            await eligibility.hide(ELIF, unknown)
    assert await marks.marks(ELIF) == {}


async def test_the_mark_of_one_student_does_not_change_the_results_of_another(marks):
    eligibility = service(marks)
    await eligibility.hide(ELIF, "vision")

    assert ids(await eligibility.eligible_pool(DENIZ)) == ["vision", "nlp"]
    assert ids((await eligibility.search(DENIZ)).items) == ["vision", "nlp", "control"]
    assert await eligibility.hidden_list(DENIZ) == []
    assert await eligibility.hidden_eligible_count(DENIZ) == 0


async def test_the_count_has_only_hidden_opportunities_that_are_eligible(marks):
    eligibility = service(marks)
    assert await eligibility.hidden_eligible_count(ELIF) == 0

    await eligibility.hide(ELIF, "control")  # hidden, not eligible
    assert await eligibility.hidden_eligible_count(ELIF) == 0

    await eligibility.hide(ELIF, "vision")  # hidden and eligible
    assert await eligibility.hidden_eligible_count(ELIF) == 1


async def test_the_hidden_list_is_newest_first_and_keeps_a_closed_opportunity(marks):
    before = service(marks)
    await before.hide(ELIF, "vision")
    await before.hide(ELIF, "nlp")

    after = service(marks, vision_status="closed")  # the owner closed it later

    items = await after.hidden_list(ELIF)
    assert [(i.opportunity.id, i.hidden_at) for i in items] == [
        ("nlp", NOON + timedelta(minutes=2)),
        ("vision", NOON + timedelta(minutes=1)),
    ]
    # The closed one is in no search and in no count, but the student can remove its mark.
    assert await after.hidden_eligible_count(ELIF) == 1
    await after.show(ELIF, "vision")
    assert [i.opportunity.id for i in await after.hidden_list(ELIF)] == ["nlp"]


async def test_a_service_with_no_marks_store_reads_as_before():
    eligibility = service(hidden=None)

    assert ids(await eligibility.eligible_pool(ELIF)) == ["vision", "nlp"]
    result = await eligibility.search(ELIF, include_hidden=True)
    assert ids(result.items) == ["vision", "nlp", "control"] and result.hidden_ids == set()
    assert await eligibility.hidden_list(ELIF) == []
    assert await eligibility.hidden_eligible_count(ELIF) == 0
