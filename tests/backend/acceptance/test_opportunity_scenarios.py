"""Acceptance scenarios of the Requirements Specification (Appendix A) for WBS-5.1.

The Gherkin runner (WBS-15.1) is not in the repository yet, so each scenario is a plain test
with its Given / When / Then steps.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
ITU = uuid4()


class BoardSpy:
    """Stands in for the Questions & Discussions boards of WBS-9.1."""

    def __init__(self):
        self.boards = []

    async def opportunity_published(self, opportunity):
        self.boards.append(opportunity.id)


@pytest.fixture
def boards():
    return BoardSpy()


@pytest.fixture
def service(boards):
    return OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), events=boards, clock=lambda: NOW
    )


@pytest.fixture
def owner():
    return CurrentUser(id=uuid4(), role="owner", verified=True)


def form(**overrides):
    data = {
        "title": "Undergraduate researcher, NLP lab",
        "description": "Turkish language models.",
        "institution_id": ITU,
        "deadline": NOW + timedelta(days=21),
    }
    return OpportunityCreate.model_validate({**data, **overrides})


async def test_us19_owner_publishes_an_opportunity_with_a_must_have_requirement(service, owner):
    # Given an owner on the form
    data = form(
        requirements=[{"rule_type": "language", "threshold": {"code": "tr", "min": "C1"}}],
        publish=True,
    )
    # When the owner adds a must-have requirement and publishes
    created = await service.create(owner, data)
    # Then the opportunity is open
    stored = await service.get(None, created.id)
    assert stored.status == "open"
    # And the requirement is stored in structured form
    [requirement] = stored.requirements
    assert requirement.rule_type == "language"
    assert requirement.threshold == {"code": "tr", "min": "C1"}
    assert requirement.must_have is True


async def test_us20_closed_opportunity_rejects_applications_and_stays_visible(service, owner):
    # Given an open opportunity
    opportunity = await service.create(owner, form(publish=True))
    assert opportunity.accepts_applications(NOW)
    # When the owner closes it
    await service.close(owner, opportunity.id)
    # Then new applications are rejected
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    closed = await service.get(student, opportunity.id)
    assert not closed.accepts_applications(NOW)
    # And it stays visible to discovery
    assert closed.status == "closed"


async def test_sc_fr27_publishing_asks_for_the_opportunitys_board(service, owner, boards):
    """SC-FR-27 is fully verifiable after WBS-9.1 (N-06). WBS-5.1 emits the event it uses."""
    # Given a verified Owner with a valid opportunity
    draft = await service.create(owner, form())
    assert boards.boards == []
    # When the Owner publishes it
    published = await service.publish(owner, draft.id)
    # Then the opportunity is open
    assert published.status == "open"
    # And exactly one board is requested for it
    assert boards.boards == [draft.id]
