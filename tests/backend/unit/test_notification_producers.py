"""Exercise the actual unmerged WBS-6.1 and WBS-9.1 service callbacks."""

import shutil
import subprocess
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

import app
from app.auth.current_user import CurrentUser
from app.eligibility.models import Profile
from app.errors import ApiError
from app.notifications import producers
from app.opportunities.models import Opportunity, Requirement

ROOT = Path(__file__).resolve().parents[3]
BOARDS = "f461b8d578ae06b9e7a915129267d0e90638b36f"
APPLICATIONS = "002068ff6cb2aab8add7e6f076c0ceca773963f1"
NOW = datetime(2026, 12, 8, tzinfo=UTC)
STUDENT = CurrentUser(UUID(int=1), "student", True)
OWNER = CurrentUser(UUID(int=2), "owner", True)
OPPORTUNITY = UUID(int=3)
BOARD = UUID(int=4)
THREAD = UUID(int=5)
INSTITUTION = UUID(int=6)


@pytest.fixture(scope="module")
def contracts(tmp_path_factory):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Pinned callback tests require Git")
    directory = tmp_path_factory.mktemp("producer_contracts")
    for source, module in [(BOARDS, "boards"), (APPLICATIONS, "applications")]:
        files = subprocess.run(
            [git, "ls-tree", "-r", "--name-only", source, f"backend/app/{module}"],
            cwd=ROOT,
            capture_output=True,
            check=False,
            text=True,
        )
        if files.returncode:
            pytest.skip(f"Missing pinned PR source {source}")
        for file in files.stdout.splitlines():
            if file.endswith(".py"):
                target = directory / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(
                    subprocess.check_output([git, "show", f"{source}:{file}"], cwd=ROOT)
                )
    prefixes = ("app.boards", "app.applications")
    existing = {name: module for name, module in sys.modules.items() if name.startswith(prefixes)}
    with pytest.MonkeyPatch.context() as patch:
        for name in existing:
            patch.delitem(sys.modules, name)
        patch.setattr(app, "__path__", [str(directory / "backend/app"), *app.__path__])
        try:
            from app.applications import interest_service, repository, schemas, service
            from app.boards import models as board_models
            from app.boards import repository as board_repository
            from app.boards import schemas as board_schemas
            from app.boards import service as board_service

            yield SimpleNamespace(
                application=service,
                repository=repository,
                interest=interest_service,
                schemas=schemas,
                board=board_service,
                posts=board_models,
                board_repository=board_repository,
                board_schemas=board_schemas,
            )
        finally:
            for name in tuple(sys.modules):
                if name.startswith(prefixes):
                    sys.modules.pop(name)


@pytest.fixture
def outbox(monkeypatch):
    db = SimpleNamespace(scalar=AsyncMock(return_value=OWNER.id), active=False)
    staged = []

    @asynccontextmanager
    async def transaction():
        assert not db.active
        db.active = True
        try:
            yield
        finally:
            db.active = False

    async def enqueue(session, topic, payload):
        from app.notifications.events import parse_event

        assert session is db and db.active
        staged.append((topic, parse_event(topic, payload)))

    monkeypatch.setattr(producers, "enqueue_notification", enqueue)
    return db, staged, transaction


class Opportunities:
    def __init__(self, db=None):
        self.db = db
        self.locked_reads = 0
        self.record = Opportunity(
            id=OPPORTUNITY,
            owner_id=OWNER.id,
            institution_id=INSTITUTION,
            title="Synthetic",
            description="Synthetic opportunity",
            status="open",
            deadline=NOW + timedelta(days=3),
            created_at=NOW,
            updated_at=NOW,
            published_at=NOW,
        )

    async def get(self, actor, oid, *, for_update=False):
        assert oid == OPPORTUNITY
        if for_update:
            assert self.db is not None and self.db.active
            self.locked_reads += 1
        return self.record


class Profiles:
    async def profile(self, student_id):
        return Profile(student_id=str(student_id))


@pytest.mark.parametrize(
    ("action", "actor", "recipient"),
    [
        ("under_review", OWNER, STUDENT),
        ("accepted", OWNER, STUDENT),
        ("rejected", OWNER, STUDENT),
        ("withdrawn", STUDENT, OWNER),
    ],
)
async def test_actual_application_history_sets_occurrence_and_recipient(
    contracts,
    outbox,
    action,
    actor,
    recipient,
):
    db, staged, transaction = outbox
    repository = contracts.repository.InMemoryApplicationRepository()
    repository.transaction = transaction
    opportunities = Opportunities(db)
    service = contracts.application.ApplicationService(
        repository,
        opportunities,
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )
    view, created = await service.apply(STUDENT, OPPORTUNITY)
    assert created and not (await service.apply(STUDENT, OPPORTUNITY))[1]
    assert opportunities.locked_reads == 2
    assert len(staged) == 1
    topic, submission = staged[0]
    assert topic == "application.status_changed"
    assert (submission.recipient_id, submission.transition_id) == (OWNER.id, view.history[-1].id)
    result = await service.change_status(actor, view.application.id, action)
    emitted = staged[1][1]
    assert (emitted.recipient_id, emitted.transition_id, emitted.application_id) == (
        recipient.id,
        result.history[-1].id,
        view.application.id,
    )
    with pytest.raises(ApiError):
        await service.change_status(actor, view.application.id, action)
    assert len(staged) == 2


async def test_locked_application_checks_current_requirements_before_enqueuing(contracts, outbox):
    db, staged, transaction = outbox
    repository = contracts.repository.InMemoryApplicationRepository()
    repository.transaction = transaction
    opportunities = Opportunities(db)
    opportunities.record = replace(
        opportunities.record,
        requirements=[Requirement(UUID(int=20), "skill", {"skill": "Python"}, True, 1)],
    )
    service = contracts.application.ApplicationService(
        repository,
        opportunities,
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )

    with pytest.raises(ApiError) as exc:
        await service.apply(STUDENT, OPPORTUNITY)
    assert (exc.value.status, exc.value.code) == (409, "not_eligible")
    assert opportunities.locked_reads == 1
    assert not staged


@pytest.mark.parametrize("action", ["accepted", "declined", "withdrawn"])
@pytest.mark.parametrize("sender", [STUDENT, OWNER])
async def test_actual_interest_sender_receiver_and_identity(contracts, outbox, action, sender):
    db, staged, transaction = outbox
    repository = contracts.repository.InMemoryInterestRequestRepository()
    repository.transaction = transaction
    service = contracts.interest.InterestRequestService(
        repository,
        Opportunities(),
        clock=lambda: NOW,
        events=producers.InterestNotifications(lambda: db),
    )
    receiver = OWNER if sender is STUDENT else STUDENT
    data = contracts.schemas.InterestCreate(
        student_id=STUDENT.id if sender is OWNER else None, message="Never put this in the outbox"
    )
    request, created = await service.send(sender, OPPORTUNITY, data)
    assert created and not (await service.send(sender, OPPORTUNITY, data))[1]
    assert len(staged) == 1
    assert staged[0][1].recipient_id == receiver.id
    assert staged[0][1].phase == "sent"
    actor, recipient = (sender, receiver) if action == "withdrawn" else (receiver, sender)
    await service.decide(actor, request.id, action)
    emitted = staged[1][1]
    assert emitted.request_id == request.id and emitted.phase == action
    assert emitted.recipient_id == recipient.id
    assert "Never put" not in emitted.model_dump_json()


async def test_interest_conflict_does_not_enqueue(contracts, outbox):
    db, staged, transaction = outbox
    repository = contracts.repository.InMemoryInterestRequestRepository()
    repository.transaction = transaction
    repository.add_if_no_pending = AsyncMock(side_effect=contracts.repository.ConcurrentChange())
    service = contracts.interest.InterestRequestService(
        repository,
        Opportunities(),
        clock=lambda: NOW,
        events=producers.InterestNotifications(lambda: db),
    )

    with pytest.raises(ApiError) as exc:
        await service.send(
            STUDENT, OPPORTUNITY, contracts.schemas.InterestCreate(message="Synthetic")
        )
    assert (exc.value.status, exc.value.code) == (409, "try_again")
    assert not staged


@pytest.mark.parametrize(
    ("kind", "asker", "notifies"),
    [
        ("question", STUDENT, True),
        ("discussion", STUDENT, False),
        ("question", OWNER, False),
        ("question", None, False),
    ],
)
async def test_actual_board_reply_hook_distinguishes_questions_and_self(
    contracts,
    outbox,
    kind,
    asker,
    notifies,
):
    db, staged, transaction = outbox
    repository = contracts.board_repository.InMemoryBoardRepository()
    repository.transaction = transaction
    parent = contracts.posts.Post(
        id=THREAD,
        board_id=BOARD,
        author_id=asker.id if asker else None,
        author_role="student",
        parent_id=None,
        kind=kind,
        question_state="open" if kind == "question" else None,
        title="Synthetic",
        body="Synthetic thread",
        visibility="visible",
        created_at=NOW,
        updated_at=NOW,
    )
    await repository.add_post(parent)

    async def question_author(statement, params):
        assert "kind='question'" in str(statement)
        post = await repository.get_post(params["parent"])
        return (
            post.author_id if post.kind == "question" and post.board_id == params["board"] else None
        )

    db.scalar.side_effect = question_author
    downstream = AsyncMock()
    service = contracts.board.BoardService(
        repository,
        events=producers.BoardNotifications(lambda: db, downstream),
    )
    reply = await service.reply(
        OWNER, THREAD, contracts.board_schemas.ReplyCreate(body="Synthetic reply")
    )
    downstream.post_created.assert_awaited_once_with(reply)
    if notifies:
        ((topic, event),) = staged
        assert topic == "board.answer_created" and (event.recipient_id, event.reply_id) == (
            STUDENT.id,
            reply.id,
        )
    else:
        assert not staged


async def test_application_source_transaction_receives_enqueue_failure(
    contracts, outbox, monkeypatch
):
    db, _, _ = outbox
    repository = contracts.repository.InMemoryApplicationRepository()
    rolled_back = False

    @asynccontextmanager
    async def transaction():
        nonlocal rolled_back
        db.active = True
        try:
            yield
        except RuntimeError:
            repository._applications.clear()
            repository._events.clear()
            rolled_back = True
            raise
        finally:
            db.active = False

    async def fail(session, topic, payload):
        assert session is db and db.active
        raise RuntimeError("synthetic queue failure")

    repository.transaction = transaction
    monkeypatch.setattr(producers, "enqueue_notification", fail)
    service = contracts.application.ApplicationService(
        repository,
        Opportunities(db),
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )
    with pytest.raises(RuntimeError, match="queue failure"):
        await service.apply(STUDENT, OPPORTUNITY)
    assert rolled_back and await repository.find(OPPORTUNITY, STUDENT.id) is None
