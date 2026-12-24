"""Rules of applications (WBS-6.1: FR-30, FR-31, FR-32)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.applications.repository import InMemoryApplicationRepository, InMemoryPeople
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser
from app.boards.repository import InMemoryBoardRepository
from app.boards.service import BoardService
from app.eligibility.models import Profile
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()


class Profiles:
    def __init__(self, *profiles):
        self._profiles = {p.student_id: p for p in profiles}

    async def profile(self, student_id):
        return self._profiles.get(str(student_id))


class Recorder:
    def __init__(self):
        self.calls = []
        self.events = []  # the history rows passed with each event

    async def application_submitted(self, application, event):
        self.calls.append(("submitted", application.id))
        self.events.append(event)

    async def application_status_changed(self, application, event):
        self.calls.append(("changed", event.previous_status, event.new_status, event.actor_id))
        self.events.append(event)


def person(role="student", verified=True):
    return CurrentUser(id=uuid4(), role=role, verified=verified)


def skilled(user, *skills):
    return Profile(student_id=str(user.id), skills=list(skills))


class World:
    """An owner with an open opportunity that requires PyTorch, and the three services."""

    def __init__(self, *profiles, with_profiles=True):
        self.clock = NOW
        self.boards = BoardService(InMemoryBoardRepository(institutions=[ITU]), clock=self.now)
        self.opportunities = OpportunityService(
            InMemoryOpportunityRepository(institutions=[ITU]), events=self.boards, clock=self.now
        )
        self.boards.opportunities = self.opportunities
        self.events = Recorder()
        self.people = InMemoryPeople()
        self.applications = ApplicationService(
            InMemoryApplicationRepository(),
            self.opportunities,
            profiles=Profiles(*profiles) if with_profiles else None,
            memberships=self.boards,
            people=self.people,
            events=self.events,
            clock=self.now,
        )
        self.owner = person("owner")

    def now(self):
        return self.clock

    async def open_opportunity(self, **overrides):
        data = {
            "title": "Research assistant",
            "description": "Vision lab.",
            "institution_id": ITU,
            "deadline": NOW + timedelta(days=10),
            "requirements": [{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
            "publish": True,
        }
        return await self.opportunities.create(
            self.owner, OpportunityCreate.model_validate({**data, **overrides})
        )


async def raises(code, coro):
    with pytest.raises(ApiError) as exc:
        await coro
    assert exc.value.code == code
    return exc.value


# --- Applying (FR-30) ---


async def test_an_eligible_student_applies_and_the_owner_is_told():
    student = person()
    world = World(skilled(student, "PyTorch"))
    opportunity = await world.open_opportunity()
    view, created = await world.applications.apply(student, opportunity.id)
    assert created and view.application.status == "submitted"
    assert [(e.previous_status, e.new_status, e.actor_id) for e in view.history] == [
        (None, "submitted", student.id)
    ]
    assert world.events.calls == [("submitted", view.application.id)]


async def test_applying_again_shows_the_existing_application():
    student = person()
    world = World(skilled(student, "PyTorch"))
    opportunity = await world.open_opportunity()
    first, _ = await world.applications.apply(student, opportunity.id)
    again, created = await world.applications.apply(student, opportunity.id)
    assert not created and again.application.id == first.application.id
    assert len(world.events.calls) == 1


async def test_a_student_who_does_not_meet_a_must_have_is_refused_with_the_reason():
    student = person()
    world = World(skilled(student, "SQL"))
    opportunity = await world.open_opportunity()
    err = await raises("not_eligible", world.applications.apply(student, opportunity.id))
    requirement = opportunity.requirements[0]
    assert err.status == 409
    assert [(f.field, f.code) for f in err.fields] == [
        (f"requirements.{requirement.id}", "skill_missing")
    ]
    assert await world.applications.mine(student) == []


async def test_missing_profile_data_cannot_be_checked_and_is_refused():
    student = person()
    world = World(Profile(student_id=str(student.id)))  # no skills given
    opportunity = await world.open_opportunity()
    err = await raises("not_eligible", world.applications.apply(student, opportunity.id))
    assert [f.code for f in err.fields] == ["missing_profile_data"]


async def test_without_a_profile_the_student_is_asked_to_complete_it():
    world = World()
    opportunity = await world.open_opportunity()
    err = await raises("not_eligible", world.applications.apply(person(), opportunity.id))
    assert [(f.field, f.code) for f in err.fields] == [("profile", "missing_profile")]


async def test_without_profile_storage_applying_answers_503():
    """Design Spec, Section 2, R3: until WBS-3.1 writes the adapter."""
    world = World(with_profiles=False)
    opportunity = await world.open_opportunity()
    err = await raises("not_configured", world.applications.apply(person(), opportunity.id))
    assert err.status == 503


async def test_a_closed_opportunity_or_a_passed_deadline_accepts_no_application():
    student = person()
    world = World(skilled(student, "PyTorch"))
    closed = await world.open_opportunity()
    await world.opportunities.close(world.owner, closed.id)
    await raises("opportunity_not_open", world.applications.apply(student, closed.id))
    late = await world.open_opportunity(deadline=NOW + timedelta(hours=1))
    world.clock = NOW + timedelta(hours=2)
    await raises("opportunity_not_open", world.applications.apply(student, late.id))


@pytest.mark.parametrize(
    ("who", "code"),
    [(person("owner"), "forbidden"), (person(verified=False), "not_verified")],
)
async def test_only_verified_students_apply(who, code):
    world = World(skilled(who, "PyTorch"))
    opportunity = await world.open_opportunity()
    await raises(code, world.applications.apply(who, opportunity.id))


async def test_a_draft_cannot_be_applied_to():
    world = World()
    draft = await world.open_opportunity(publish=False)
    await raises("opportunity_not_found", world.applications.apply(person(), draft.id))


# --- Status changes (FR-31) ---


async def applied():
    student = person()
    world = World(skilled(student, "PyTorch"))
    opportunity = await world.open_opportunity()
    view, _ = await world.applications.apply(student, opportunity.id)
    return world, student, opportunity, view.application


async def test_the_owner_reviews_then_accepts_and_every_change_is_recorded():
    world, student, _, application = await applied()
    await world.applications.change_status(world.owner, application.id, "under_review")
    view = await world.applications.change_status(world.owner, application.id, "accepted")
    assert view.application.status == "accepted"
    assert [(e.previous_status, e.new_status) for e in view.history] == [
        (None, "submitted"),
        ("submitted", "under_review"),
        ("under_review", "accepted"),
    ]
    assert ("changed", "under_review", "accepted", world.owner.id) in world.events.calls


async def test_an_accepted_student_becomes_a_member_of_the_opportunity():
    world, student, opportunity, application = await applied()
    await world.applications.change_status(world.owner, application.id, "accepted")
    labels = await world.boards.repository.member_labels(
        [student.id], opportunity_id=opportunity.id, today=NOW.date()
    )
    assert labels == {student.id: "current_member"}


async def test_the_owner_may_decide_directly_from_submitted():
    world, _, _, application = await applied()
    view = await world.applications.change_status(world.owner, application.id, "rejected")
    assert view.application.status == "rejected"


async def test_the_student_withdraws_before_a_decision_only():
    world, student, _, application = await applied()
    view = await world.applications.change_status(student, application.id, "withdrawn")
    assert view.application.status == "withdrawn"
    world2, student2, _, application2 = await applied()
    await world2.applications.change_status(world2.owner, application2.id, "accepted")
    await raises(
        "invalid_status_change",
        world2.applications.change_status(student2, application2.id, "withdrawn"),
    )


async def test_each_side_may_only_set_its_own_statuses():
    world, student, _, application = await applied()
    await raises("not_owner", world.applications.change_status(student, application.id, "accepted"))
    await raises(
        "forbidden", world.applications.change_status(world.owner, application.id, "withdrawn")
    )


async def test_final_statuses_do_not_change():
    world, _, _, application = await applied()
    await world.applications.change_status(world.owner, application.id, "rejected")
    err = await raises(
        "invalid_status_change",
        world.applications.change_status(world.owner, application.id, "accepted"),
    )
    assert err.status == 409


async def test_other_users_do_not_see_or_change_an_application():
    world, _, _, application = await applied()
    stranger = person("owner")
    await raises("application_not_found", world.applications.get(stranger, application.id))
    await raises(
        "application_not_found",
        world.applications.change_status(stranger, application.id, "accepted"),
    )
    await raises("application_not_found", world.applications.get(stranger, uuid4()))


# --- Reading (FR-32 and the owner's list) ---


async def test_my_applications_newest_first_with_history():
    student = person()
    world = World(skilled(student, "PyTorch"))
    first = await world.open_opportunity(title="First")
    second = await world.open_opportunity(title="Second")
    await world.applications.apply(student, first.id)
    world.clock = NOW + timedelta(minutes=1)
    await world.applications.apply(student, second.id)
    mine = await world.applications.mine(student)
    assert [v.application.opportunity_id for v in mine] == [second.id, first.id]
    assert all(len(v.history) == 1 for v in mine)


async def test_only_the_owner_lists_the_applicants():
    world, student, opportunity, application = await applied()
    listed = await world.applications.applicants(world.owner, opportunity.id)
    assert [v.application.id for v in listed] == [application.id]
    await raises("not_owner", world.applications.applicants(student, opportunity.id))


# --- Events carry their history row (notifications, #86) ---


async def test_each_event_carries_the_history_row_it_describes():
    """The notification of a change uses the history row's ID as its stable identity."""
    world, student, _, application = await applied()
    view = await world.applications.change_status(world.owner, application.id, "under_review")
    submitted, reviewed = world.events.events
    assert [e.id for e in view.history] == [submitted.id, reviewed.id]
    assert (submitted.previous_status, submitted.new_status, submitted.actor_id) == (
        None,
        "submitted",
        student.id,
    )
    assert (reviewed.previous_status, reviewed.new_status, reviewed.actor_id) == (
        "submitted",
        "under_review",
        world.owner.id,
    )


# --- Names and members (FR-50) ---


async def test_the_owner_sees_each_applicants_name():
    first, second = person(), person()
    world = World(skilled(first, "PyTorch"), skilled(second, "PyTorch"))
    world.people.known.update({first.id: "Ayşe Yılmaz", second.id: "Mehmet Demir"})
    opportunity = await world.open_opportunity()
    await world.applications.apply(first, opportunity.id)
    world.clock = NOW + timedelta(minutes=1)
    await world.applications.apply(second, opportunity.id)
    views = await world.applications.applicants(world.owner, opportunity.id)
    assert [v.student_name for v in views] == ["Mehmet Demir", "Ayşe Yılmaz"]
    # A student's own list carries no names.
    (mine,) = await world.applications.mine(first)
    assert mine.student_name is None


async def test_everyone_sees_the_member_count_and_only_insiders_see_names():
    member, other = person(), person()
    world = World(skilled(member, "PyTorch"))
    world.people.known[member.id] = "Ayşe Yılmaz"
    opportunity = await world.open_opportunity()
    world.people.memberships.append((member.id, opportunity.id, NOW.date(), None))
    for viewer in (world.owner, member):
        view = await world.applications.members(viewer, opportunity.id)
        assert view.count == 1
        assert [(m.name, m.since) for m in view.members] == [("Ayşe Yılmaz", NOW.date())]
    for viewer in (other, person("owner"), None):
        view = await world.applications.members(viewer, opportunity.id)
        assert (view.count, view.members) == (1, None)


async def test_former_and_future_members_are_not_counted():
    current, former, future = person(), person(), person()
    world = World()
    opportunity = await world.open_opportunity()
    today = NOW.date()
    world.people.memberships += [
        (current.id, opportunity.id, today - timedelta(days=30), None),
        (former.id, opportunity.id, today - timedelta(days=30), today - timedelta(days=1)),
        (future.id, opportunity.id, today + timedelta(days=1), None),
        (current.id, uuid4(), today, None),  # another opportunity
    ]
    view = await world.applications.members(world.owner, opportunity.id)
    assert [m.user_id for m in view.members] == [current.id]
    # A former member is an outsider now.
    assert (await world.applications.members(former, opportunity.id)).members is None


async def test_the_members_of_a_draft_are_hidden_like_the_draft():
    world = World()
    draft = await world.open_opportunity(publish=False)
    await raises("opportunity_not_found", world.applications.members(person(), draft.id))
    assert (await world.applications.members(world.owner, draft.id)).count == 0
