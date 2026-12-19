"""PostgreSQL storage of applications (WBS-6.1): migration 005, the SQL repository and the
one transaction of a status change, its history and the membership. How to run: see
test_opportunity_storage.py."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import make_url, text
from sqlalchemy.exc import IntegrityError

from app.applications.db_repository import SqlApplicationRepository
from app.applications.models import Application, ApplicationEvent
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser, authenticate
from app.boards.db_repository import SqlBoardRepository
from app.boards.service import BoardService
from app.credits.profile_runtime import bind_profile_reward
from app.db import Database, async_database_url, create_engine
from app.eligibility.models import Profile
from app.main import create_app
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.runtime_config import ProfileRuntimeConfig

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


@pytest.fixture
def institution(database):
    institution_id = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
    return institution_id


def person(database, role):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    add_user(database, user.id, role)
    return user


class Profiles:
    async def profile(self, student_id):
        return Profile(student_id=str(student_id), skills=["PyTorch"])


class FailingEvents:
    async def application_submitted(self, application, event):
        return None

    async def application_status_changed(self, application, event):
        raise RuntimeError("notification failed")


def services(engine, events=None):
    """The three services on one Database, as app/main.py builds them."""
    database = Database(engine)
    boards = BoardService(SqlBoardRepository(database))
    opportunities = OpportunityService(SqlOpportunityRepository(database), events=boards)
    boards.opportunities = opportunities
    applications = ApplicationService(
        SqlApplicationRepository(database),
        opportunities,
        profiles=Profiles(),
        memberships=boards,
        events=events,
    )
    return opportunities, applications, SqlBoardRepository(database)


async def published(opportunities, owner, institution):
    return await opportunities.create(
        owner,
        OpportunityCreate(
            title="RA",
            description="Lab.",
            institution_id=institution,
            deadline=datetime.now(UTC) + timedelta(days=9),
            requirements=[{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
            publish=True,
        ),
    )


# --- Migration 005 ---


def test_migration_005_goes_up_down_and_up():
    name = new_database("005")
    try:
        tables = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        assert {"applications", "application_events"} <= {r[0] for r in query(name, tables)}
        alembic(name, "downgrade", "004")
        assert not {"applications", "application_events"} & {r[0] for r in query(name, tables)}
        alembic(name, "upgrade", "005")
    finally:
        drop_database(name)


# --- The repository ---


async def test_one_application_per_student_and_opportunity(database, engine, institution):
    opportunities, _, _ = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    repository = SqlApplicationRepository(Database(engine))

    def application():
        return Application(uuid4(), opportunity.id, student.id, "submitted", NOW, NOW)

    async with repository.transaction():
        first, created = await repository.add_if_absent(application())
        second, created_again = await repository.add_if_absent(application())
    assert created and not created_again and second.id == first.id
    with pytest.raises(IntegrityError):  # the unique constraint behind it
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO applications (id, opportunity_id, student_id) VALUES (:id, :o, :s)"
                ),
                {"id": uuid4(), "o": opportunity.id, "s": student.id},
            )


async def test_history_keeps_the_order_of_changes_with_the_same_time(database, engine, institution):
    opportunities, _, _ = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    repository = SqlApplicationRepository(Database(engine))
    application = Application(uuid4(), opportunity.id, student.id, "submitted", NOW, NOW)
    steps = [(None, "submitted"), ("submitted", "under_review"), ("under_review", "accepted")]
    async with repository.transaction():
        await repository.add_if_absent(application)
        for previous, new in steps:
            await repository.add_event(
                ApplicationEvent(uuid4(), application.id, owner.id, previous, new, NOW)
            )
        history = await repository.history([application.id])
    assert [(e.previous_status, e.new_status) for e in history[application.id]] == steps


@pytest.mark.parametrize(
    ("previous", "new"),
    [("submitted", "submitted"), (None, "approved")],  # no change; an unknown status
)
async def test_the_database_rejects_an_invalid_history_row(
    database, engine, institution, previous, new
):
    opportunities, _, _ = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    repository = SqlApplicationRepository(Database(engine))
    application = Application(uuid4(), opportunity.id, student.id, "submitted", NOW, NOW)
    async with repository.transaction():
        await repository.add_if_absent(application)
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add_event(
                ApplicationEvent(uuid4(), application.id, None, previous, new, NOW)
            )


# --- The whole flow on PostgreSQL ---


async def test_apply_accept_and_membership_in_one_transaction(database, engine, institution):
    opportunities, applications, boards = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    view, created = await applications.apply(student, opportunity.id)
    assert created
    accepted = await applications.change_status(owner, view.application.id, "accepted")
    assert [e.new_status for e in accepted.history] == ["submitted", "accepted"]
    async with boards.transaction():
        labels = await boards.member_labels(
            [student.id], opportunity_id=opportunity.id, today=datetime.now(UTC).date()
        )
    assert labels == {student.id: "current_member"}


async def test_a_failure_after_accepting_undoes_status_history_and_membership(
    database, engine, institution
):
    opportunities, applications, boards = services(engine)
    _, failing, _ = services(engine, events=FailingEvents())
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    view, _ = await applications.apply(student, opportunity.id)
    with pytest.raises(RuntimeError, match="notification failed"):
        await failing.change_status(owner, view.application.id, "accepted")
    stored = await applications.get(student, view.application.id)
    assert stored.application.status == "submitted"
    assert [e.new_status for e in stored.history] == ["submitted"]
    async with boards.transaction():
        labels = await boards.member_labels(
            [student.id], opportunity_id=opportunity.id, today=datetime.now(UTC).date()
        )
    assert labels == {}


def test_the_running_app_saves_profile_rewards_once_and_applies(database, institution, tmp_path):
    """The public profile API writes the evidence read by the real application service."""
    owner, student = person(database, "owner"), person(database, "student")
    query(database, "UPDATE users SET verified_at = now() WHERE id = $1", student.id)
    storage = tmp_path / "private-cv"
    storage.mkdir(mode=0o700)
    storage_id = uuid4()
    (storage / ".cv-storage-id").write_text(str(storage_id), encoding="ascii")
    config = ProfileRuntimeConfig(
        database_url=make_url(async_database_url(url(database))),
        storage_root=storage,
        storage_id=storage_id,
        consent_policy=CvConsentPolicy(revision="integration-test", external_services=()),
    )
    app = create_app(
        database_url=url(database),
        profile_config=config,
        profile_reward_factory=bind_profile_reward,
        run_profile_workers=False,
    )
    current = {"user": owner}
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        created = client.post(
            "/opportunities",
            json={
                "title": "RA",
                "description": "Lab.",
                "institution_id": str(institution),
                "deadline": (datetime.now(UTC) + timedelta(days=9)).isoformat(),
                "publish": True,
            },
        ).json()
        current["user"] = student
        resp = client.post(f"/opportunities/{created['id']}/applications")
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "not_eligible"
        assert client.get("/applications/mine").json() == {"items": []}
        profile = {
            "education": [
                {
                    "institution": "ITU",
                    "degree_level": "bachelor_student",
                    "field": "Computer Engineering",
                    "start_date": "2023-09-01",
                }
            ],
            "skills": ["Python"],
            "projects": [{"title": "Project", "description": "Synthetic project"}],
            "interests": ["Research"],
        }
        for _ in range(2):
            saved = client.patch("/profiles/me", json=profile)
            assert saved.status_code == 200, saved.text
            assert saved.json()["completeness"]["qualifies_for_reward"]
        assert client.get("/credits/ai-allowance").json()["credit_balance"] == 10
        applied = client.post(f"/opportunities/{created['id']}/applications")
        assert applied.status_code == 201, applied.text
        assert len(client.get("/applications/mine").json()["items"]) == 1
    assert (
        query(database, "SELECT balance FROM credit_accounts WHERE user_id = $1", student.id)[0][
            "balance"
        ]
        == 10
    )


async def test_applying_waits_for_a_close_at_the_same_moment_and_is_refused(
    database, engine, institution
):
    """Review of #73 (Ahmet Yusuf): applying locks the opportunity, like a close does. While
    the owner's close holds the lock, the application waits; after the close it sees a closed
    opportunity and is refused, instead of using the state from before the close."""
    import asyncio

    from app.errors import ApiError
    from app.opportunities.db_repository import SqlOpportunityRepository as Repo

    opportunities, applications, _ = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    closing = Repo(Database(engine))  # another Database: its own transaction
    async with closing.transaction():
        locked = await closing.get(opportunity.id, for_update=True)
        applying = asyncio.create_task(applications.apply(student, opportunity.id))
        await asyncio.sleep(0.5)
        assert not applying.done()  # it waits for the lock
        locked.status = "closed"
        await closing.update(locked)
    with pytest.raises(ApiError) as exc:
        await applying
    assert exc.value.code == "opportunity_not_open"
    assert await applications.mine(student) == []


async def test_applying_after_waiting_checks_the_new_requirements(database, engine, institution):
    """Second review of #73 (Ahmet Yusuf): the owner replaces the must-have PyTorch with Python
    while the application waits for the lock. The student has PyTorch but not Python, so the
    application must be refused with the new requirements, not saved with the old ones."""
    import asyncio

    from app.errors import ApiError
    from app.opportunities.db_repository import SqlOpportunityRepository as Repo
    from app.opportunities.models import Requirement

    opportunities, applications, _ = services(engine)
    owner, student = person(database, "owner"), person(database, "student")
    opportunity = await published(opportunities, owner, institution)
    editing = Repo(Database(engine))  # another Database: its own transaction
    async with editing.transaction():
        locked = await editing.get(opportunity.id, for_update=True)
        locked.requirements = [Requirement(uuid4(), "skill", {"skill": "Python"}, True, 1.0)]
        await editing.update(locked)
        applying = asyncio.create_task(applications.apply(student, opportunity.id))
        await asyncio.sleep(0.5)
        assert not applying.done()  # it waits for the lock
    with pytest.raises(ApiError) as exc:
        await applying
    assert exc.value.code == "not_eligible"
    assert await applications.mine(student) == []
