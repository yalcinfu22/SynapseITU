"""Rules of interest requests (WBS-6.1 part 2: FR-33)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from user_directory_fakes import KnownUsers, known

from app.applications.interest_service import InterestRequestService
from app.applications.repository import InMemoryInterestRequestRepository
from app.applications.schemas import InterestCreate
from app.auth.current_user import CurrentUser
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()


def person(role="student", verified=True):
    """A user the directory knows (#109): the recipient checks look it up."""
    return known(CurrentUser(id=uuid4(), role=role, verified=verified))


class Recorder:
    def __init__(self):
        self.calls = []

    async def interest_request_sent(self, request):
        self.calls.append(("sent", request.id))

    async def interest_request_decided(self, request, previous):
        self.calls.append(("decided", request.id, previous, request.status))


class World:
    def __init__(self, users=()):
        self.opportunities = OpportunityService(
            InMemoryOpportunityRepository(institutions=[ITU]), clock=lambda: NOW
        )
        self.events = Recorder()
        self.interest = InterestRequestService(
            InMemoryInterestRequestRepository(users=users),
            self.opportunities,
            directory=KnownUsers(),
            events=self.events,
            clock=lambda: NOW,
        )
        self.owner = person("owner")

    async def opportunity(self, publish=True):
        form = OpportunityCreate(
            title="RA",
            description="Lab.",
            institution_id=ITU,
            deadline=NOW + timedelta(days=9),
            publish=publish,
        )
        return await self.opportunities.create(self.owner, form)


async def raises(code, coro):
    with pytest.raises(ApiError) as exc:
        await coro
    assert exc.value.code == code
    return exc.value


async def test_a_student_writes_to_the_owner_and_a_second_request_returns_the_pending_one():
    world = World()
    opportunity = await world.opportunity()
    student = person()
    sent, created = await world.interest.send(
        student, opportunity.id, InterestCreate(message="I would like to join.")
    )
    assert created
    assert (sent.student_id, sent.owner_id, sent.initiator, sent.status) == (
        student.id,
        world.owner.id,
        "student",
        "pending",
    )
    again, created_again = await world.interest.send(student, opportunity.id, InterestCreate())
    assert not created_again and again.id == sent.id
    # The owner writing to the same student also gets the pending request of the two.
    from_owner, created_by_owner = await world.interest.send(
        world.owner, opportunity.id, InterestCreate(student_id=student.id)
    )
    assert not created_by_owner and from_owner.id == sent.id
    assert world.events.calls == [("sent", sent.id)]


async def test_an_owner_writes_to_a_student_about_their_own_opportunity():
    world = World()
    opportunity = await world.opportunity()
    student = person()
    sent, created = await world.interest.send(
        world.owner, opportunity.id, InterestCreate(student_id=student.id)
    )
    assert created and (sent.initiator, sent.student_id) == ("owner", student.id)
    other_owner = person("owner")
    await raises(
        "not_owner",
        world.interest.send(other_owner, opportunity.id, InterestCreate(student_id=student.id)),
    )


async def test_the_student_field_is_required_for_an_owner_and_not_allowed_for_a_student():
    world = World()
    opportunity = await world.opportunity()
    err = await raises(
        "validation_failed", world.interest.send(world.owner, opportunity.id, InterestCreate())
    )
    assert err.fields[0].field == "student_id"
    err = await raises(
        "validation_failed",
        world.interest.send(person(), opportunity.id, InterestCreate(student_id=uuid4())),
    )
    assert err.fields[0].code == "not_allowed"


async def test_an_unknown_student_is_not_found():
    existing = person()
    world = World(users=[existing.id])
    opportunity = await world.opportunity()
    await raises(
        "student_not_found",
        world.interest.send(world.owner, opportunity.id, InterestCreate(student_id=uuid4())),
    )


@pytest.mark.parametrize(
    ("who", "code"),
    [(person("admin"), "forbidden"), (person(verified=False), "not_verified")],
)
async def test_only_verified_students_and_owners_send(who, code):
    world = World()
    opportunity = await world.opportunity()
    await raises(code, world.interest.send(who, opportunity.id, InterestCreate()))


async def test_no_request_about_a_draft_or_an_archived_opportunity():
    world = World()
    draft = await world.opportunity(publish=False)
    await raises("opportunity_not_found", world.interest.send(person(), draft.id, InterestCreate()))
    archived = await world.opportunity()
    await world.opportunities.archive(world.owner, archived.id)
    await raises(
        "opportunity_not_available", world.interest.send(person(), archived.id, InterestCreate())
    )


async def sent_by_student():
    world = World()
    opportunity = await world.opportunity()
    student = person()
    request, _ = await world.interest.send(student, opportunity.id, InterestCreate())
    return world, student, request


@pytest.mark.parametrize("decision", ["accepted", "declined"])
async def test_the_receiver_answers_and_the_sender_is_told(decision):
    world, student, request = await sent_by_student()
    answered = await world.interest.decide(world.owner, request.id, decision)
    assert (answered.status, answered.decided_at) == (decision, NOW)
    assert ("decided", request.id, "pending", decision) in world.events.calls


async def test_the_sender_withdraws_an_unanswered_request():
    world, student, request = await sent_by_student()
    assert (await world.interest.decide(student, request.id, "withdrawn")).status == "withdrawn"


async def test_each_side_does_only_its_own_part():
    world, student, request = await sent_by_student()
    await raises("not_receiver", world.interest.decide(student, request.id, "accepted"))
    await raises("not_sender", world.interest.decide(world.owner, request.id, "withdrawn"))


async def test_an_answered_request_does_not_change_and_a_new_one_can_be_sent():
    world, student, request = await sent_by_student()
    await world.interest.decide(world.owner, request.id, "declined")
    err = await raises(
        "invalid_status_change", world.interest.decide(world.owner, request.id, "accepted")
    )
    assert err.status == 409
    new, created = await world.interest.send(student, request.opportunity_id, InterestCreate())
    assert created and new.id != request.id  # only a pending request blocks a new one


async def test_only_its_two_people_see_a_request():
    world, student, request = await sent_by_student()
    assert (await world.interest.get(world.owner, request.id)).id == request.id
    await raises("interest_request_not_found", world.interest.get(person(), request.id))
    await raises(
        "interest_request_not_found", world.interest.decide(person(), request.id, "accepted")
    )
    assert [r.id for r in await world.interest.mine(student)] == [request.id]
    assert [r.id for r in await world.interest.mine(world.owner)] == [request.id]
    assert await world.interest.mine(person()) == []


# --- The recipient (UC-10, #109) ---


async def test_an_owner_cannot_write_to_someone_who_is_not_a_student():
    """Not a student and unknown give the same 404: the endpoint cannot probe accounts."""
    world = World()
    opportunity = await world.opportunity()
    other_owner = person("owner")
    await raises(
        "student_not_found",
        world.interest.send(world.owner, opportunity.id, InterestCreate(student_id=other_owner.id)),
    )


@pytest.mark.parametrize(
    ("verified", "suspended", "code"),
    [(False, False, "recipient_not_verified"), (True, True, "recipient_unavailable")],
)
async def test_an_owner_writes_only_to_a_verified_active_student(verified, suspended, code):
    world = World()
    opportunity = await world.opportunity()
    student = known(person(), verified=verified, suspended=suspended)
    await raises(
        code,
        world.interest.send(world.owner, opportunity.id, InterestCreate(student_id=student.id)),
    )
    assert world.events.calls == []
    assert await world.interest.mine(world.owner) == []


@pytest.mark.parametrize(
    ("verified", "suspended", "code"),
    [(False, False, "recipient_not_verified"), (True, True, "recipient_unavailable")],
)
async def test_a_student_writes_only_to_a_verified_active_owner(verified, suspended, code):
    world = World()
    opportunity = await world.opportunity()
    known(world.owner, verified=verified, suspended=suspended)
    student = person()
    await raises(code, world.interest.send(student, opportunity.id, InterestCreate()))
    assert world.events.calls == []
    assert await world.interest.mine(student) == []


async def test_an_owner_who_is_no_longer_an_owner_cannot_be_contacted():
    world = World()
    opportunity = await world.opportunity()
    known(world.owner, role="student")  # an admin changed the role
    await raises(
        "recipient_unavailable", world.interest.send(person(), opportunity.id, InterestCreate())
    )


async def test_a_pending_request_is_not_returned_once_the_recipient_is_suspended():
    """The check comes before the pending-request lookup, so sending again does not show a
    request to someone who may no longer write to this recipient."""
    world = World()
    opportunity = await world.opportunity()
    student = person()
    sent, created = await world.interest.send(
        world.owner, opportunity.id, InterestCreate(student_id=student.id)
    )
    assert created
    known(student, suspended=True)
    await raises(
        "recipient_unavailable",
        world.interest.send(world.owner, opportunity.id, InterestCreate(student_id=student.id)),
    )


# --- The other person: name always, e-mail once accepted ---


class Contacts:
    def __init__(self, *people):
        self.known = {p.id: (f"Name {i}", f"person{i}@example.test") for i, p in enumerate(people)}

    async def contacts(self, user_ids):
        return {i: self.known[i] for i in user_ids if i in self.known}


async def test_each_side_sees_the_others_name_and_the_email_only_once_accepted():
    world, student, request = await sent_by_student()
    world.interest.contacts = Contacts(student, world.owner)
    pending = await world.interest.other_parties(student, [request])
    assert (pending[request.id].name, pending[request.id].email) == ("Name 1", None)
    owner_view = await world.interest.other_parties(world.owner, [request])
    assert (owner_view[request.id].name, owner_view[request.id].email) == ("Name 0", None)

    accepted = await world.interest.decide(world.owner, request.id, "accepted")
    assert (await world.interest.other_parties(student, [accepted]))[accepted.id].email == (
        "person1@example.test"
    )
    assert (await world.interest.other_parties(world.owner, [accepted]))[accepted.id].email == (
        "person0@example.test"
    )


@pytest.mark.parametrize("decision", ["declined", "withdrawn"])
async def test_a_declined_or_withdrawn_request_shares_no_email(decision):
    world, student, request = await sent_by_student()
    world.interest.contacts = Contacts(student, world.owner)
    who = world.owner if decision == "declined" else student
    answered = await world.interest.decide(who, request.id, decision)
    other = await world.interest.other_parties(student, [answered])
    assert other[answered.id].email is None


async def test_nobody_else_gets_a_contact_and_no_directory_means_none():
    world, student, request = await sent_by_student()
    assert await world.interest.other_parties(student, [request]) == {}
    world.interest.contacts = Contacts(student, world.owner)
    await world.interest.decide(world.owner, request.id, "accepted")
    accepted = await world.interest.get(student, request.id)
    assert await world.interest.other_parties(person(), [accepted]) == {}
