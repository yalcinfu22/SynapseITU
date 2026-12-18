"""The shared transaction of app/db.py on PostgreSQL (review of #70). How to run: see
test_opportunity_storage.py.

Every test writes rows to a scratch table and then reads it from a fresh connection, so
"saved" means committed, not only visible inside the transaction.
"""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from postgres import add_user, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.boards.db_repository import SqlBoardRepository
from app.boards.service import BoardService
from app.db import Database, PoolSettings, RollbackOnly, create_engine
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

pytestmark = requires_postgres


@pytest.fixture(scope="module")
def database():
    name = new_database()
    query(name, "CREATE TABLE tx_probe (label text NOT NULL)")
    yield name
    drop_database(name)


@pytest.fixture
async def engine(database):
    engine = create_engine(url(database))
    yield engine
    await engine.dispose()


@pytest.fixture
def db(engine):
    return Database(engine)


@pytest.fixture
def saved(database):
    """The labels committed by this test (each test uses its own prefix)."""
    prefix = uuid4().hex[:8]

    def labels():
        rows = query(database, "SELECT label FROM tx_probe WHERE label LIKE $1", f"{prefix}%")
        return sorted(r["label"].removeprefix(prefix) for r in rows)

    labels.prefix = prefix
    return labels


async def write(db: Database, label: str) -> None:
    await db.session().execute(text("INSERT INTO tx_probe VALUES (:label)"), {"label": label})


class StepFailed(Exception):
    pass


async def failing_step(db: Database, label: str) -> None:
    """A step of another module: it writes, then fails."""
    async with db.transaction():
        await write(db, label)
        raise StepFailed


# --- Joining and committing ---


async def test_a_joined_transaction_commits_with_its_owner(db, saved):
    p = saved.prefix
    async with db.transaction():
        await write(db, p + "outer")
        async with db.transaction():
            await write(db, p + "inner")
    assert saved() == ["inner", "outer"]


async def test_a_caught_failure_of_a_joined_step_rolls_everything_back(db, saved):
    """Finding 2 of #70: the caller catches the error of a step that already wrote."""
    p = saved.prefix
    with pytest.raises(RollbackOnly):
        async with db.transaction():
            await write(db, p + "outer")
            with contextlib.suppress(StepFailed):  # swallowed by the caller
                await failing_step(db, p + "inner")
    assert saved() == []


async def test_a_savepoint_undoes_only_the_failed_step(db, saved):
    p = saved.prefix
    async with db.transaction():
        await write(db, p + "outer")
        with contextlib.suppress(StepFailed):  # allowed: the step ran in a savepoint
            async with db.savepoint():
                await failing_step(db, p + "inner")
        await write(db, p + "after")
    assert saved() == ["after", "outer"]


async def test_a_failure_caught_inside_a_savepoint_spoils_only_the_savepoint(db, saved):
    p = saved.prefix
    async with db.transaction():
        await write(db, p + "outer")
        with pytest.raises(RollbackOnly):
            async with db.savepoint():
                with contextlib.suppress(StepFailed):
                    await failing_step(db, p + "inner")
    assert saved() == ["outer"]


async def test_an_exception_rolls_back_and_leaves_no_transaction_behind(db, saved):
    p = saved.prefix
    with pytest.raises(StepFailed):
        async with db.transaction():
            await write(db, p + "lost")
            raise StepFailed
    assert saved() == []
    with pytest.raises(RuntimeError, match="outside"):
        db.session()
    async with db.transaction():  # the next transaction starts cleanly
        await write(db, p + "next")
    assert saved() == ["next"]


async def test_cancellation_rolls_back(db, saved):
    p = saved.prefix
    started = asyncio.Event()

    async def request():
        async with db.transaction():
            await write(db, p + "lost")
            started.set()
            await asyncio.sleep(10)

    task = asyncio.create_task(request())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert saved() == []


# --- One task, one session (finding 1 of #70) ---


async def test_a_child_task_cannot_use_or_join_its_parents_transaction(db, saved):
    p = saved.prefix

    async def child_uses_session():
        db.session()

    async def child_joins():
        async with db.transaction():
            await write(db, p + "child")

    async with db.transaction():
        await write(db, p + "parent")
        with pytest.raises(RuntimeError, match="another task"):
            await asyncio.create_task(child_uses_session())
        with pytest.raises(RuntimeError, match="another task"):
            await asyncio.create_task(child_joins())
    assert saved() == ["parent"]


async def test_a_session_cannot_be_used_after_its_transaction_ended(db, saved):
    """A task created inside the transaction runs after it closed: its copied context still
    names the old session, which must not be usable."""
    release = asyncio.Event()

    async def late_child():
        await release.wait()
        db.session()

    async with db.transaction():
        child = asyncio.create_task(late_child())
    release.set()
    with pytest.raises(RuntimeError, match="outside"):
        await child


@pytest.mark.parametrize(
    "parent_fails", [True, False], ids=["parent-rolled-back", "parent-committed"]
)
async def test_a_late_child_cannot_open_an_implicit_transaction(db, saved, parent_fails):
    """Second review of #70 (Yusuf's reproduction): a task started inside a transaction runs
    after it ended. Its transaction() must not commit on its own, whatever the parent did."""
    p = saved.prefix
    release = asyncio.Event()

    async def late_child():
        await release.wait()
        async with db.transaction():
            await write(db, p + "child")

    child = None
    with contextlib.suppress(StepFailed):
        async with db.transaction():
            child = asyncio.create_task(late_child())
            await write(db, p + "parent")
            if parent_fails:
                raise StepFailed
    release.set()
    [result] = await asyncio.gather(child, return_exceptions=True)
    assert isinstance(result, RuntimeError)
    assert saved() == ([] if parent_fails else ["parent"])


async def test_a_late_child_commits_with_an_explicit_independent_transaction(db, saved):
    """The positive control: the same late child, asking for its own transaction, commits."""
    p = saved.prefix
    release = asyncio.Event()

    async def late_worker():
        await release.wait()
        async with db.independent_transaction():
            await write(db, p + "worker")

    with pytest.raises(StepFailed):
        async with db.transaction():
            worker = asyncio.create_task(late_worker())
            raise StepFailed
    release.set()
    await worker
    assert saved() == ["worker"]


async def test_a_worker_commits_on_its_own_with_an_independent_transaction(db, saved):
    p = saved.prefix

    async def worker():
        async with db.independent_transaction():
            await write(db, p + "worker")

    with pytest.raises(StepFailed):
        async with db.transaction():
            await write(db, p + "request")
            await asyncio.create_task(worker())
            raise StepFailed
    assert saved() == ["worker"]


async def test_concurrent_requests_have_their_own_transactions(db, saved):
    p = saved.prefix

    async def request(label, fail):
        async with db.transaction():
            await write(db, p + label)
            await asyncio.sleep(0.05)  # both are open at the same time
            if fail:
                raise StepFailed

    results = await asyncio.gather(
        request("ok", False), request("failed", True), return_exceptions=True
    )
    assert isinstance(results[1], StepFailed)
    assert saved() == ["ok"]


async def test_the_pool_recovers_after_failed_transactions(database, saved):
    """With one connection and no overflow, a connection kept by a failed transaction would
    make the next one wait until the pool timeout."""
    engine = create_engine(url(database), PoolSettings(1, 0, 2, 5))
    db = Database(engine)
    p = saved.prefix
    try:
        for _ in range(3):
            with pytest.raises(RollbackOnly):
                async with db.transaction():
                    with contextlib.suppress(StepFailed):
                        await failing_step(db, p + "lost")
        async with db.transaction():
            await write(db, p + "kept")
    finally:
        await engine.dispose()
    assert saved() == ["kept"]


# --- The real repositories: publication and board in one transaction (#70) ---


class FailAfterTheBoard:
    """Creates the board with the real BoardService, then fails: as a later step of the same
    publication would (a notification, say)."""

    def __init__(self, boards: BoardService) -> None:
        self.boards = boards

    async def opportunity_published(self, opportunity) -> None:
        await self.boards.opportunity_published(opportunity)
        raise StepFailed


@pytest.mark.parametrize("create_published", [False, True])
async def test_a_failure_after_the_real_board_insert_undoes_publication_and_board(
    database, db, create_published
):
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    add_user(database, owner.id, "owner")
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    boards = BoardService(SqlBoardRepository(db))
    opportunities = OpportunityService(
        SqlOpportunityRepository(db), events=FailAfterTheBoard(boards)
    )
    boards.opportunities = opportunities
    form = OpportunityCreate(
        title="RA",
        description="Lab.",
        institution_id=institution,
        deadline=datetime.now(UTC) + timedelta(days=9),
        requirements=[],
        publish=create_published,
    )
    if create_published:
        with pytest.raises(StepFailed):
            await opportunities.create(owner, form)
    else:
        draft = await opportunities.create(owner, form)
        with pytest.raises(StepFailed):
            await opportunities.publish(owner, draft.id)

    rows = query(
        database,
        "SELECT o.status, b.id AS board FROM opportunities o "
        "LEFT JOIN group_boards b ON b.opportunity_id = o.id WHERE o.owner_id = $1",
        owner.id,
    )
    if create_published:
        assert rows == []  # nothing was created
    else:
        assert [(r["status"], r["board"]) for r in rows] == [("draft", None)]


async def test_a_failed_owner_answer_lookup_does_not_keep_the_reply(database, db):
    """Review of #70: the reply and its owner-answer lookup are one transaction, so a client
    told "failed" can retry without a duplicate reply."""
    from app.boards.schemas import ReplyCreate, ThreadCreate

    class BrokenOpportunities:
        async def get(self, user, opportunity_id, **_):
            raise StepFailed  # e.g. the opportunity read fails

    author = CurrentUser(id=uuid4(), role="student", verified=True)
    add_user(database, author.id, "student")
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    add_user(database, owner.id, "owner")
    boards = BoardService(SqlBoardRepository(db))
    opportunities = OpportunityService(SqlOpportunityRepository(db), events=boards)
    boards.opportunities = opportunities
    published = await opportunities.create(
        owner,
        OpportunityCreate(
            title="RA",
            description="Lab.",
            institution_id=institution,
            deadline=datetime.now(UTC) + timedelta(days=9),
            requirements=[],
            publish=True,
        ),
    )
    board = await boards.opportunity_board(published.id)
    thread = await boards.create_thread(
        author, board.id, ThreadCreate(kind="question", title="Q?", body="Body")
    )
    boards.opportunities = BrokenOpportunities()
    with pytest.raises(StepFailed):
        await boards.reply_with_owner_answer(author, thread.id, ReplyCreate(body="An answer"))
    rows = query(database, "SELECT id FROM posts WHERE parent_id = $1", thread.id)
    assert rows == []
