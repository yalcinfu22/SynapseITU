"""Acceptance scenarios of the Requirements Specification (Appendix A) for WBS-6.1 part 2:
US-24 and US-25. Plain tests with Given / When / Then steps (no Gherkin runner yet)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from user_directory_fakes import KnownUsers, known

from app.applications.interest_service import InterestRequestService
from app.applications.repository import InMemoryInterestRequestRepository
from app.applications.schemas import InterestCreate
from app.auth.current_user import CurrentUser
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()
OWNER = known(CurrentUser(id=uuid4(), role="owner", verified=True))
STUDENT = known(CurrentUser(id=uuid4(), role="student", verified=True))


@pytest.fixture
async def world():
    opportunities = OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), clock=lambda: NOW
    )
    interest = InterestRequestService(
        InMemoryInterestRequestRepository(),
        opportunities,
        directory=KnownUsers(),
        clock=lambda: NOW,
    )
    form = OpportunityCreate(
        title="RA",
        description="Vision lab.",
        institution_id=ITU,
        deadline=NOW + timedelta(days=9),
        publish=True,
    )
    return interest, await opportunities.create(OWNER, form)


async def test_us24_a_student_sends_an_interest_request_with_a_message(world):
    interest, opportunity = world
    # Given a verified student and a published opportunity
    # When the student sends an interest request with a message
    request, created = await interest.send(
        STUDENT, opportunity.id, InterestCreate(message="I have worked with PyTorch.")
    )
    # Then a pending request reaches the owner
    assert created and request.status == "pending" and request.receiver() == OWNER.id
    # And sending again shows that request instead of a new one
    again, created_again = await interest.send(STUDENT, opportunity.id, InterestCreate())
    assert not created_again and again.id == request.id


async def test_us25_the_receiver_answers_the_request(world):
    interest, opportunity = world
    request, _ = await interest.send(OWNER, opportunity.id, InterestCreate(student_id=STUDENT.id))
    # Given a pending request from the owner, when the student accepts it
    answered = await interest.decide(STUDENT, request.id, "accepted")
    # Then the decision is saved
    assert answered.status == "accepted"
    assert (await interest.get(OWNER, request.id)).status == "accepted"
