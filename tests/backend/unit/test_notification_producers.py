"""Recovered producer callback cases using the merged domain services."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from user_directory_fakes import KnownUsers, known

from app.applications import interest_service, repository, schemas, service
from app.auth.current_user import CurrentUser
from app.boards import models as board_models
from app.boards import repository as board_repository
from app.boards import schemas as board_schemas
from app.boards import service as board_service
from app.eligibility.models import Profile
from app.errors import ApiError
from app.notifications import producers
from app.opportunities.models import Opportunity, Requirement

NOW = datetime(2026, 12, 8, tzinfo=UTC)
STUDENT = CurrentUser(UUID(int=1), "student", True)
OWNER = CurrentUser(UUID(int=2), "owner", True)
OPPORTUNITY = UUID(int=3)
BOARD = UUID(int=4)
THREAD = UUID(int=5)
INSTITUTION = UUID(int=6)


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
    outbox,
    action,
    actor,
    recipient,
):
    db, staged, transaction = outbox
    repo = repository.InMemoryApplicationRepository()
    repo.transaction = transaction
    opportunities = Opportunities(db)
    app_service = service.ApplicationService(
        repo,
        opportunities,
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )
    view, created = await app_service.apply(STUDENT, OPPORTUNITY)
    assert created and not (await app_service.apply(STUDENT, OPPORTUNITY))[1]
    assert opportunities.locked_reads == 2
    # The owner receives the application and the student gets a confirmation (#178).
    assert [(topic, e.recipient_id, e.side, e.application_id) for topic, e in staged] == [
        ("application.submitted", OWNER.id, "owner", view.application.id),
        ("application.submitted", STUDENT.id, "student", view.application.id),
    ]
    result = await app_service.change_status(actor, view.application.id, action)
    topic, emitted = staged[2]
    assert topic == "application.status_changed"
    assert (emitted.recipient_id, emitted.transition_id, emitted.application_id) == (
        recipient.id,
        result.history[-1].id,
        view.application.id,
    )
    with pytest.raises(ApiError):
        await app_service.change_status(actor, view.application.id, action)
    assert len(staged) == 3


async def test_locked_application_checks_current_requirements_before_enqueuing(outbox):
    db, staged, transaction = outbox
    repo = repository.InMemoryApplicationRepository()
    repo.transaction = transaction
    opportunities = Opportunities(db)
    opportunities.record = replace(
        opportunities.record,
        requirements=[Requirement(UUID(int=20), "skill", {"skill": "Python"}, True, 1)],
    )
    app_service = service.ApplicationService(
        repo,
        opportunities,
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )

    with pytest.raises(ApiError) as exc:
        await app_service.apply(STUDENT, OPPORTUNITY)
    assert (exc.value.status, exc.value.code) == (409, "not_eligible")
    assert opportunities.locked_reads == 1
    assert not staged


@pytest.mark.parametrize("action", ["accepted", "declined", "withdrawn"])
@pytest.mark.parametrize("sender", [STUDENT, OWNER])
async def test_actual_interest_sender_receiver_and_identity(outbox, action, sender):
    db, staged, transaction = outbox
    repo = repository.InMemoryInterestRequestRepository()
    repo.transaction = transaction
    known(STUDENT)
    known(OWNER)
    app_service = interest_service.InterestRequestService(
        repo,
        Opportunities(),
        directory=KnownUsers(),
        clock=lambda: NOW,
        events=producers.InterestNotifications(lambda: db),
    )
    receiver = OWNER if sender is STUDENT else STUDENT
    data = schemas.InterestCreate(
        student_id=STUDENT.id if sender is OWNER else None, message="Never put this in the outbox"
    )
    request, created = await app_service.send(sender, OPPORTUNITY, data)
    assert created and not (await app_service.send(sender, OPPORTUNITY, data))[1]
    assert len(staged) == 1
    assert staged[0][1].recipient_id == receiver.id
    assert staged[0][1].phase == "sent"
    actor, recipient = (sender, receiver) if action == "withdrawn" else (receiver, sender)
    await app_service.decide(actor, request.id, action)
    emitted = staged[1][1]
    assert emitted.request_id == request.id and emitted.phase == action
    assert emitted.recipient_id == recipient.id
    assert "Never put" not in emitted.model_dump_json()


async def test_interest_conflict_does_not_enqueue(outbox):
    db, staged, transaction = outbox
    repo = repository.InMemoryInterestRequestRepository()
    repo.transaction = transaction
    repo.add_if_no_pending = AsyncMock(side_effect=repository.ConcurrentChange())
    known(OWNER)
    app_service = interest_service.InterestRequestService(
        repo,
        Opportunities(),
        directory=KnownUsers(),
        clock=lambda: NOW,
        events=producers.InterestNotifications(lambda: db),
    )

    with pytest.raises(ApiError) as exc:
        await app_service.send(STUDENT, OPPORTUNITY, schemas.InterestCreate(message="Synthetic"))
    assert (exc.value.status, exc.value.code) == (409, "try_again")
    assert not staged


@pytest.mark.parametrize(
    ("kind", "asker", "notifies"),
    [
        ("question", STUDENT, True),
        ("discussion", STUDENT, True),
        ("question", OWNER, False),
        ("discussion", OWNER, False),
        ("question", None, False),
    ],
)
async def test_actual_board_reply_hook_notifies_question_and_discussion_authors_not_self(
    outbox,
    kind,
    asker,
    notifies,
):
    db, staged, transaction = outbox
    repo = board_repository.InMemoryBoardRepository()
    repo.transaction = transaction
    parent = board_models.Post(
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
    await repo.add_post(parent)

    async def thread_author(statement, params):
        assert "kind IN ('question','discussion')" in str(statement)
        post = await repo.get_post(params["parent"])
        found = post.board_id == params["board"] and post.kind in ("question", "discussion")
        row = SimpleNamespace(author_id=post.author_id, kind=post.kind) if found else None
        return SimpleNamespace(one_or_none=lambda: row)

    db.execute = AsyncMock(side_effect=thread_author)
    downstream = AsyncMock()
    app_service = board_service.BoardService(
        repo,
        events=producers.BoardNotifications(lambda: db, downstream),
    )
    reply = await app_service.reply(
        OWNER, THREAD, board_schemas.ReplyCreate(body="Synthetic reply")
    )
    downstream.post_created.assert_awaited_once_with(reply)
    if notifies:
        ((topic, event),) = staged
        assert topic == "board.answer_created"
        assert (event.recipient_id, event.reply_id, event.parent_kind) == (
            STUDENT.id,
            reply.id,
            kind,
        )
    else:
        assert not staged


async def test_application_source_transaction_receives_enqueue_failure(outbox, monkeypatch):
    db, _, _ = outbox
    repo = repository.InMemoryApplicationRepository()
    rolled_back = False

    @asynccontextmanager
    async def transaction():
        nonlocal rolled_back
        db.active = True
        try:
            yield
        except RuntimeError:
            repo._applications.clear()
            repo._events.clear()
            rolled_back = True
            raise
        finally:
            db.active = False

    async def fail(session, topic, payload):
        assert session is db and db.active
        raise RuntimeError("synthetic queue failure")

    repo.transaction = transaction
    monkeypatch.setattr(producers, "enqueue_notification", fail)
    app_service = service.ApplicationService(
        repo,
        Opportunities(db),
        profiles=Profiles(),
        clock=lambda: NOW,
        events=producers.ApplicationNotifications(lambda: db),
    )
    with pytest.raises(RuntimeError, match="queue failure"):
        await app_service.apply(STUDENT, OPPORTUNITY)
    assert rolled_back and await repo.find(OPPORTUNITY, STUDENT.id) is None
