"""PostgreSQL storage of votes, accepted answers, memberships and reports (WBS-9.1, part 2):
migration 004 and the SQL repository. How to run: see test_opportunity_storage.py."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.boards.db_repository import SqlBoardRepository
from app.boards.models import Membership, Post, Report
from app.db import Database, create_engine

pytestmark = requires_postgres

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
TODAY = NOW.date()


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
def users(database):
    def create(count=1):
        ids = [uuid4() for _ in range(count)]
        for user_id in ids:
            add_user(database, user_id, role="student")
        return ids

    return create


@pytest.fixture
def institution(database):
    institution_id = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
    return institution_id


def post(board_id, author_id, *, parent_id=None, **overrides) -> Post:
    kind = "reply" if parent_id else "question"
    data = {
        "id": uuid4(),
        "board_id": board_id,
        "author_id": author_id,
        "author_role": "student",
        "parent_id": parent_id,
        "kind": kind,
        "question_state": "open" if kind == "question" else None,
        "title": None if parent_id else "Deadline?",
        "body": "When is it?",
        "visibility": "visible",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return Post(**{**data, **overrides})


async def thread_with_replies(repository, asker, *answerers):
    async with repository.transaction():
        board = await repository.find_board()
        question = post(board.id, asker)
        await repository.add_post(question)
        replies = [post(board.id, a, parent_id=question.id) for a in answerers]
        for reply in replies:
            await repository.add_post(reply)
    return question, replies


# --- Migration 004 ---


def test_migration_004_goes_up_down_and_up():
    name = new_database("004")
    try:
        tables = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        new = {"post_votes", "accepted_answers", "memberships", "reports"}
        assert new <= {r[0] for r in query(name, tables)}
        alembic(name, "downgrade", "003")
        assert not new & {r[0] for r in query(name, tables)}
        alembic(name, "upgrade", "004")
    finally:
        drop_database(name)


# --- Votes (FR-48) ---


async def test_one_vote_per_user_changed_withdrawn_and_summed(repository, users):
    asker, voter, other = users(3)
    question, _ = await thread_with_replies(repository, asker)
    async with repository.transaction():
        await repository.set_vote(question.id, voter, 1, NOW)
        await repository.set_vote(question.id, other, 1, NOW)
        await repository.set_vote(question.id, voter, -1, NOW)  # changes, does not add
        assert await repository.get_vote(question.id, voter) == -1
        assert await repository.scores([question.id]) == {question.id: 0}
        assert await repository.votes_of(voter, [question.id]) == {question.id: -1}
        await repository.delete_vote(question.id, voter)
        unvoted = uuid4()
        assert await repository.scores([question.id, unvoted]) == {question.id: 1, unvoted: 0}


async def test_the_database_allows_only_plus_or_minus_one(engine, repository, users):
    asker, voter = users(2)
    question, _ = await thread_with_replies(repository, asker)
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO post_votes (post_id, voter_id, value) VALUES (:p, :v, 2)"),
                {"p": question.id, "v": voter},
            )


# --- Accepted answers (FR-49) ---


async def test_an_accepted_answer_is_stored_once(repository, users):
    asker, answerer = users(2)
    question, (reply,) = await thread_with_replies(repository, asker, answerer)
    async with repository.transaction():
        assert await repository.accepted_answer(question.id) is None
        await repository.add_accepted_answer(question.id, reply.id, NOW)
        assert await repository.accepted_answer(question.id) == reply.id
    with pytest.raises(IntegrityError):  # a second accepted answer for the question
        async with repository.transaction():
            await repository.add_accepted_answer(question.id, reply.id, NOW)


async def test_the_database_refuses_an_answer_that_replies_to_another_question(repository, users):
    asker, answerer = users(2)
    question, _ = await thread_with_replies(repository, asker)
    _, (elsewhere,) = await thread_with_replies(repository, asker, answerer)
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add_accepted_answer(question.id, elsewhere.id, NOW)


# --- Members (FR-50) ---


async def test_member_labels_from_recorded_memberships(repository, users, institution):
    current, former, future, outsider = users(4)
    async with repository.transaction():
        for user_id, start, end in [
            (current, date(2025, 1, 1), None),
            (current, date(2020, 1, 1), date(2021, 1, 1)),  # an old one too: still current
            (former, date(2024, 1, 1), date(2025, 6, 30)),
            (future, TODAY + timedelta(days=10), None),
        ]:
            await repository.add_membership(
                Membership(uuid4(), user_id, institution, None, start, end)
            )
        labels = await repository.member_labels(
            [current, former, future, outsider], institution_id=institution, today=TODAY
        )
    assert labels == {current: "current_member", former: "former_member"}


@pytest.mark.parametrize(
    ("target", "dates"),
    [
        ("both", "start_date"),  # two targets
        ("none", "start_date"),  # no target
        ("institution", "end_before_start"),
    ],
)
async def test_the_database_refuses_an_invalid_membership(
    engine, users, institution, target, dates
):
    (user,) = users(1)
    institution_value = "NULL" if target == "none" else ":institution"
    opportunity_value = ":opportunity" if target == "both" else "NULL"
    end = "DATE '2020-01-01'" if dates == "end_before_start" else "NULL"
    opportunity = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO opportunities (id, institution_id, title, description, deadline,"
                " status) VALUES (:id, :institution, 't', 'd', now(), 'draft')"
            ),
            {"id": opportunity, "institution": institution},
        )
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO memberships (id, user_id, institution_id, opportunity_id,"
                    f" start_date, end_date) VALUES (:id, :user, {institution_value},"
                    f" {opportunity_value}, DATE '2025-01-01', {end})"
                ),
                {
                    "id": uuid4(),
                    "user": user,
                    "institution": institution,
                    "opportunity": opportunity,
                },
            )


# --- Reports (FR-51) ---


def report(reporter, post_id, **overrides) -> Report:
    data = {
        "id": uuid4(),
        "reporter_id": reporter,
        "post_id": post_id,
        "target_user_id": None,
        "reason": "Spam",
        "status": "open",
        "created_at": NOW,
    }
    return Report(**{**data, **overrides})


async def test_one_open_report_per_reporter_and_post(repository, users):
    asker, reporter, other = users(3)
    question, _ = await thread_with_replies(repository, asker)
    async with repository.transaction():
        await repository.add_report(report(reporter, question.id))
        await repository.add_report(report(other, question.id))
        assert await repository.has_open_report(reporter, question.id)
    with pytest.raises(IntegrityError):  # the partial unique index of migration 004
        async with repository.transaction():
            await repository.add_report(report(reporter, question.id))


async def test_an_open_report_has_exactly_one_target(repository, users):
    (reporter,) = users(1)
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add_report(report(reporter, None))
