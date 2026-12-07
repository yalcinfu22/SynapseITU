"""Acceptance scenarios of the Requirements Specification (Appendix A) for WBS-6.1:
US-21 to US-23. Plain tests with Given / When / Then steps (no Gherkin runner yet, WBS-15.1)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.applications.repository import InMemoryApplicationRepository
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser
from app.eligibility.models import Profile
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
ELIF = CurrentUser(id=uuid4(), role="student", verified=True)


class Profiles:
    async def profile(self, student_id):
        if student_id == ELIF.id:
            return Profile(student_id=str(ELIF.id), skills=["Python", "PyTorch"])
        return Profile(student_id=str(student_id), skills=["SQL"])


@pytest.fixture
async def world():
    opportunities = OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), clock=lambda: NOW
    )
    applications = ApplicationService(
        InMemoryApplicationRepository(), opportunities, profiles=Profiles(), clock=lambda: NOW
    )
    form = OpportunityCreate(
        title="NLP research assistant",
        description="Turkish NLP lab.",
        institution_id=ITU,
        deadline=NOW + timedelta(days=14),
        requirements=[{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
        publish=True,
    )
    opportunity = await opportunities.create(OWNER, form)
    return applications, opportunity


async def test_us21_an_eligible_student_applies(world):
    applications, opportunity = world
    # Given a verified, eligible student and an open opportunity
    # When the student selects "Apply"
    view, created = await applications.apply(ELIF, opportunity.id)
    # Then the application is created with the status "submitted"
    assert created and view.application.status == "submitted"
    # And a student who is not eligible is refused with the reason
    other = CurrentUser(id=uuid4(), role="student", verified=True)
    with pytest.raises(ApiError) as exc:
        await applications.apply(other, opportunity.id)
    assert exc.value.code == "not_eligible" and exc.value.fields


async def test_us22_the_student_sees_status_and_history(world):
    applications, opportunity = world
    view, _ = await applications.apply(ELIF, opportunity.id)
    await applications.change_status(OWNER, view.application.id, "under_review")
    # When the student opens "My applications"
    [mine] = await applications.mine(ELIF)
    # Then the current status and every change are shown
    assert mine.application.status == "under_review"
    assert [e.new_status for e in mine.history] == ["submitted", "under_review"]


async def test_us23_the_owner_changes_the_status_and_it_is_recorded(world):
    applications, opportunity = world
    view, _ = await applications.apply(ELIF, opportunity.id)
    # Given a submitted application, when the owner accepts it
    accepted = await applications.change_status(OWNER, view.application.id, "accepted")
    # Then the status changes and the change is in the history, with the owner as actor
    assert accepted.application.status == "accepted"
    assert (accepted.history[-1].new_status, accepted.history[-1].actor_id) == (
        "accepted",
        OWNER.id,
    )
    # And a decision is final: the student can no longer withdraw
    with pytest.raises(ApiError) as exc:
        await applications.change_status(ELIF, view.application.id, "withdrawn")
    assert exc.value.code == "invalid_status_change"
