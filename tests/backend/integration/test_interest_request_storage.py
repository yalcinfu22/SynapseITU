"""PostgreSQL storage of interest requests (WBS-6.1, part 2): migration 006 and the SQL
repository. How to run: see test_opportunity_storage.py."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.applications.db_repository import SqlInterestRequestRepository
from app.applications.interest_service import InterestRequestService
from app.applications.models import InterestRequest
from app.applications.schemas import InterestCreate
from app.auth.current_user import CurrentUser
from app.auth.user_directory import SqlUserDirectory
from app.db import Database, create_engine
from app.errors import ApiError
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

pytestmark = requires_postgres

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def database():
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture
async def engine(database):
    engine = create_engine(url(database))
    yield engine
    await engine.dispose()


def person(database, role, *, verified=True):
    """A user in the database, verified as its CurrentUser says (the recipient checks of #109
    read verification from the database)."""
    user = CurrentUser(id=uuid4(), role=role, verified=verified)
    add_user(database, user.id, role)
    if verified:
        query(database, "UPDATE users SET verified_at = now() WHERE id = $1", user.id)
    return user


@pytest.fixture
async def setup(database, engine):
    """An owner with a published opportunity, a student, and the services on one Database."""
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    db = Database(engine)
    opportunities = OpportunityService(SqlOpportunityRepository(db))
    interest = InterestRequestService(
        SqlInterestRequestRepository(db), opportunities, directory=SqlUserDirectory(db)
    )
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await opportunities.create(
        owner,
        OpportunityCreate(
            title="RA",
            description="Lab.",
            institution_id=institution,
            deadline=datetime.now(UTC) + timedelta(days=9),
            publish=True,
        ),
    )
    return interest, SqlInterestRequestRepository(db), opportunity, owner, student


def test_migration_006_goes_up_down_and_up():
    name = new_database("006")
    try:
        tables = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        assert "interest_requests" in {r[0] for r in query(name, tables)}
        alembic(name, "downgrade", "005")
        assert "interest_requests" not in {r[0] for r in query(name, tables)}
        alembic(name, "upgrade", "006")
    finally:
        drop_database(name)


async def test_one_pending_request_per_opportunity_student_and_owner(setup):
    interest, repository, opportunity, owner, student = setup

    def request(initiator):
        return InterestRequest(
            uuid4(), opportunity.id, student.id, owner.id, initiator, None, "pending", NOW, NOW
        )

    async with repository.transaction():
        first, created = await repository.add_if_no_pending(request("student"))
        second, created_again = await repository.add_if_no_pending(request("owner"))
    assert created and not created_again and second.id == first.id
    # After an answer, a new request can be sent.
    await interest.decide(owner, first.id, "declined")
    async with repository.transaction():
        third, created_third = await repository.add_if_no_pending(request("student"))
    assert created_third and third.id != first.id


async def test_an_unknown_student_is_not_found(setup):
    interest, _, opportunity, owner, _ = setup
    with pytest.raises(ApiError) as exc:
        await interest.send(owner, opportunity.id, InterestCreate(student_id=uuid4()))
    assert exc.value.code == "student_not_found"


@pytest.mark.parametrize(
    "sql",
    [
        # the same person on both sides
        "INSERT INTO interest_requests (id, opportunity_id, student_id, owner_id, initiator)"
        " VALUES (:id, :o, :s, :s, 'student')",
        # answered without a time
        "INSERT INTO interest_requests (id, opportunity_id, student_id, owner_id, initiator,"
        " status) VALUES (:id, :o, :s, :w, 'student', 'accepted')",
        # an unknown initiator
        "INSERT INTO interest_requests (id, opportunity_id, student_id, owner_id, initiator)"
        " VALUES (:id, :o, :s, :w, 'admin')",
    ],
)
async def test_the_database_rejects_an_invalid_request(engine, setup, sql):
    _, _, opportunity, owner, student = setup
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text(sql), {"id": uuid4(), "o": opportunity.id, "s": student.id, "w": owner.id}
            )


async def test_send_answer_and_list_on_postgresql(setup):
    interest, _, opportunity, owner, student = setup
    sent, created = await interest.send(student, opportunity.id, InterestCreate(message="Hi."))
    assert created
    answered = await interest.decide(owner, sent.id, "accepted")
    assert answered.status == "accepted" and answered.decided_at is not None
    assert [r.id for r in await interest.mine(student)] == [sent.id]
    assert (await interest.get(owner, sent.id)).message == "Hi."


async def test_a_request_answered_at_the_same_moment_does_not_break_sending(setup, engine):
    """Review of #74 (Ahmet Yusuf): the pending request is answered between the refused
    insert and the lookup. The repository tries again and saves the new request instead of
    failing. The race is made exact by answering the request between the two statements."""
    interest, repository, opportunity, owner, student = setup
    first, _ = await interest.send(student, opportunity.id, InterestCreate())

    original_find = repository.find_pending
    answered = False

    async def find_after_the_answer(*args):
        nonlocal answered
        if not answered:  # the other side answers right now, in its own transaction
            answered = True
            other = SqlInterestRequestRepository(Database(engine))  # its own transaction
            async with other.transaction():
                pending = await other.get(first.id, for_update=True)
                pending.status, pending.decided_at, pending.updated_at = "declined", NOW, NOW
                await other.update(pending)
        return await original_find(*args)

    repository.find_pending = find_after_the_answer
    request = InterestRequest(
        uuid4(), opportunity.id, student.id, owner.id, "student", None, "pending", NOW, NOW
    )
    async with repository.transaction():
        stored, created = await repository.add_if_no_pending(request)
    assert created and stored.id == request.id


async def test_a_pending_request_that_keeps_changing_gives_409_try_again(setup, database):
    """Review of #74 (kept from Yusuf's temporary test): if the pending request disappears
    before every lookup, the repository gives up after its attempts, the API answers 409
    try_again and nothing new is saved."""
    interest, repository, opportunity, owner, student = setup
    first, _ = await interest.send(student, opportunity.id, InterestCreate(message="Hello"))

    async def always_gone(*args, **kwargs):  # answered just before each lookup
        return None

    interest.repository.find_pending = always_gone
    with pytest.raises(ApiError) as error:
        await interest.send(student, opportunity.id, InterestCreate(message="Again"))
    assert (error.value.status, error.value.code) == (409, "try_again")
    rows = query(database, "SELECT id FROM interest_requests WHERE student_id = $1", student.id)
    assert [r["id"] for r in rows] == [first.id]


# --- The recipient (UC-10, #109) ---


async def test_an_owner_cannot_write_to_an_unverified_student(setup, database):
    interest, _, opportunity, owner, _ = setup
    unverified = person(database, "student", verified=False)
    with pytest.raises(ApiError) as exc:
        await interest.send(owner, opportunity.id, InterestCreate(student_id=unverified.id))
    assert exc.value.code == "recipient_not_verified"
    rows = query(database, "SELECT id FROM interest_requests WHERE student_id = $1", unverified.id)
    assert rows == []


async def test_a_send_waits_for_a_suspension_at_the_same_moment_and_is_refused(
    setup, database, engine
):
    """The recipient's row is locked by the lookup (#173): a suspension that is being saved
    makes the send wait, and the send then sees the suspended account."""
    import asyncio

    interest, _, opportunity, owner, student = setup
    async with engine.begin() as admin:
        await admin.execute(
            text("UPDATE users SET suspended_at = now() WHERE id = :id"), {"id": student.id}
        )
        sending = asyncio.create_task(
            interest.send(owner, opportunity.id, InterestCreate(student_id=student.id))
        )
        await asyncio.sleep(0.5)
        assert not sending.done()  # it waits for the admin's change
    with pytest.raises(ApiError) as exc:
        await sending
    assert exc.value.code == "recipient_unavailable"
    rows = query(database, "SELECT id FROM interest_requests WHERE student_id = $1", student.id)
    assert rows == []
