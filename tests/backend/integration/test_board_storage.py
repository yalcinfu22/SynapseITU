"""PostgreSQL storage of the Questions & Discussions boards (WBS-9.1): migration 003 and the
SQL repository. How to run: see test_opportunity_storage.py."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth.current_user import CurrentUser, authenticate
from app.boards.db_repository import SqlBoardRepository
from app.boards.models import Board, Post
from app.db import Database, create_engine
from app.main import create_app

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
def repository(engine):
    return SqlBoardRepository(Database(engine))


@pytest.fixture
def author(database):
    user_id = uuid4()
    add_user(database, user_id, role="student")
    return user_id


def board(**target) -> Board:
    scope = (
        "opportunity"
        if target.get("opportunity_id")
        else "institution"
        if target.get("institution_id")
        else "general"
    )
    return Board(
        id=uuid4(),
        scope=scope,
        institution_id=target.get("institution_id"),
        opportunity_id=target.get("opportunity_id"),
        created_at=NOW,
    )


def post(board_id, author_id, *, parent_id=None, minutes=0, **overrides) -> Post:
    kind = "reply" if parent_id else "question"
    data = {
        "id": uuid4(),
        "board_id": board_id,
        "author_id": author_id,
        "author_role": "student",
        "parent_id": parent_id,
        "kind": kind,
        "question_state": "open" if kind == "question" else None,
        "title": None if parent_id else "Is the lab open to 2nd-years?",
        "body": "I am in my second year.",
        "visibility": "visible",
        "created_at": NOW + timedelta(minutes=minutes),
        "updated_at": NOW + timedelta(minutes=minutes),
    }
    return Post(**{**data, **overrides})


# --- Migration 003 ---


def test_migration_003_creates_the_boards_of_what_exists_and_goes_down_and_up():
    name = new_database("002")
    try:
        institution_id, published_id, draft_id = uuid4(), uuid4(), uuid4()
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
        for opportunity_id, status, published in [
            (published_id, "open", NOW),
            (draft_id, "draft", None),
        ]:
            query(
                name,
                """INSERT INTO opportunities (id, institution_id, title, description, deadline,
                   status, published_at) VALUES ($1, $2, 't', 'd', $3, $4, $5)""",
                opportunity_id,
                institution_id,
                NOW + timedelta(days=1),
                status,
                published,
            )
        alembic(name, "upgrade", "003")
        boards = {
            (r["scope"], r["institution_id"], r["opportunity_id"])
            for r in query(name, "SELECT scope, institution_id, opportunity_id FROM group_boards")
        }
        assert boards == {
            ("general", None, None),
            ("institution", institution_id, None),
            ("opportunity", None, published_id),  # the draft has no board
        }
        alembic(name, "downgrade", "002")
        tables = {
            r[0] for r in query(name, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        }
        assert not {"group_boards", "posts"} & tables
        alembic(name, "upgrade", "head")
    finally:
        drop_database(name)


# --- The database rules (data contract of WBS-14.7) ---


async def test_there_can_be_only_one_general_board(engine):
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO group_boards (id, scope) VALUES (:id, 'general')"),
                {"id": uuid4()},
            )


async def test_a_reply_must_be_on_its_parents_board(engine, repository, author):
    async with repository.transaction():
        general = await repository.find_board()
        thread = post(general.id, author)
        await repository.add_post(thread)
    institution_id = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO institutions (id, name) VALUES (:id, 'Other')"),
            {"id": institution_id},
        )
    async with repository.transaction():
        elsewhere = await repository.add_board_if_missing(board(institution_id=institution_id))
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add_post(post(elsewhere.id, author, parent_id=thread.id))


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": None},  # a question needs a title
        {"question_state": None},  # a question has a state
        {"kind": "discussion"},  # a discussion has no question state
        {"body": "   "},
        {"author_role": "visitor"},
        {"visibility": "deleted"},
    ],
)
async def test_the_database_rejects_an_invalid_post(repository, author, overrides):
    async with repository.transaction():
        general = await repository.find_board()
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add_post(post(general.id, author, **overrides))


# --- The repository ---


async def test_add_board_if_missing_keeps_one_board_per_target(repository):
    async with repository.transaction():
        first = await repository.add_board_if_missing(board())
        second = await repository.add_board_if_missing(board())
    assert first.id == second.id


async def test_threads_and_replies_are_stored_and_listed(repository, author):
    async with repository.transaction():
        general = await repository.find_board()
        older = post(general.id, author, minutes=1)
        newer = post(general.id, author, minutes=2)
        hidden = post(general.id, author, minutes=3, visibility="hidden")
        for item in (older, newer, hidden):
            await repository.add_post(item)
        first = post(general.id, author, parent_id=older.id, minutes=4)
        second = post(general.id, author, parent_id=older.id, minutes=5)
        for item in (second, first):
            await repository.add_post(item)
    async with repository.transaction():
        assert await repository.get_post(older.id) == older
        listed = await repository.list_threads(general.id, "question", limit=100, offset=0)
        counts = {s.thread.id: s.reply_count for s in listed}
        assert counts[older.id] == 2 and counts[newer.id] == 0 and hidden.id not in counts
        ids = [s.thread.id for s in listed]
        assert ids.index(newer.id) < ids.index(older.id)  # newest first
        assert [r.id for r in await repository.list_replies(older.id)] == [first.id, second.id]


async def test_a_deleted_author_leaves_an_anonymous_post(engine, repository, author):
    async with repository.transaction():
        general = await repository.find_board()
        kept = post(general.id, author)
        await repository.add_post(kept)
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": author})
    async with repository.transaction():
        stored = await repository.get_post(kept.id)
    assert stored is not None and stored.author_id is None


# --- The running app: publishing creates the board in PostgreSQL (FR-27) ---


def test_the_app_creates_the_board_on_publishing_and_marks_the_owner_answer(database):
    institution_id = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    add_user(database, owner.id, "owner")
    add_user(database, student.id, "student")
    app = create_app(database_url=url(database))
    current = {"user": owner}
    app.dependency_overrides[authenticate] = lambda: current["user"]
    deadline = (datetime.now(UTC) + timedelta(days=9)).isoformat()
    with TestClient(app) as client:
        created = client.post(
            "/opportunities",
            json={
                "title": "RA",
                "description": "Lab.",
                "institution_id": str(institution_id),
                "deadline": deadline,
                "publish": True,
            },
        )
        assert created.status_code == 201, created.text
        board_resp = client.get(f"/boards/opportunities/{created.json()['id']}")
        assert board_resp.status_code == 200, board_resp.text
        board_id = board_resp.json()["id"]

        current["user"] = student
        thread = client.post(
            f"/boards/{board_id}/threads",
            json={"kind": "question", "title": "Paper needed?", "body": "Is a paper required?"},
        ).json()
        current["user"] = owner
        assert (
            client.post(f"/posts/{thread['id']}/replies", json={"body": "No."}).status_code == 201
        )
        opened = client.get(f"/posts/{thread['id']}").json()
    assert [(r["author_role"], r["owner_answer"]) for r in opened["replies"]] == [("owner", True)]
    rows = query(
        database,
        "SELECT count(*) FROM group_boards WHERE opportunity_id = $1",
        UUID(created.json()["id"]),
    )
    assert rows[0][0] == 1
