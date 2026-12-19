"""Board events map only authoritative actions to the existing credit service."""

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.boards.models import Post
from app.credits.board_events import BoardCreditEvents
from app.credits.service import Answer, CreditSettings

NOW = datetime.now(UTC)


def post(kind="question", *, parent_id=None, author_id=None):
    return Post(
        uuid4(),
        uuid4(),
        author_id or uuid4(),
        "student",
        parent_id,
        kind,
        "open" if kind == "question" else None,
        "Title" if parent_id is None else None,
        "Body",
        "visible",
        NOW,
        NOW,
    )


@pytest.fixture
def world(monkeypatch):
    repository = Mock()
    repository.get_post = AsyncMock()
    downstream = Mock()
    for name in ("post_created", "vote_changed", "answer_accepted", "report_created"):
        setattr(downstream, name, AsyncMock())
    events = BoardCreditEvents(Mock(), repository, downstream=downstream)
    credits = Mock()
    for name in ("reward_post", "reward_upvote", "settle_question"):
        setattr(credits, name, AsyncMock())
    driver = object()
    policy = CreditSettings()
    bound = AsyncMock(return_value=(driver, credits, policy))
    monkeypatch.setattr(events, "_bound", bound)
    return events, repository, downstream, credits, driver, policy, bound


async def test_post_awards_and_forwards(world):
    events, _, downstream, credits, driver, policy, _ = world
    item = post()
    await events.post_created(item)
    credits.reward_post.assert_awaited_once_with(
        driver, policy=policy, post_id=item.id, author_id=item.author_id, verified=True
    )
    downstream.post_created.assert_awaited_once_with(item)


async def test_only_entering_upvote_on_question_reply_awards(world):
    events, repository, downstream, credits, driver, policy, _ = world
    question = post()
    answer = post("reply", parent_id=question.id)
    voter = uuid4()
    repository.get_post.return_value = question
    await events.vote_changed(answer, voter, -1, 1)
    credits.reward_upvote.assert_awaited_once_with(
        driver, policy=policy, answer_id=answer.id, voter_id=voter, author_id=answer.author_id
    )
    downstream.vote_changed.assert_awaited_once_with(answer, voter, -1, 1)


@pytest.mark.parametrize("previous,current", [(1, None), (None, -1), (1, -1), (1, 1)])
async def test_other_vote_changes_do_not_award(world, previous, current):
    events, _, downstream, credits, _, _, bound = world
    item = post("reply", parent_id=uuid4())
    voter = uuid4()
    await events.vote_changed(item, voter, previous, current)
    credits.reward_upvote.assert_not_awaited()
    bound.assert_not_awaited()
    downstream.vote_changed.assert_awaited_once_with(item, voter, previous, current)


async def test_no_reward_for_thread_discussion_reply_or_deleted_author(world):
    events, repository, _, credits, _, _, bound = world
    discussion = post("discussion")
    reply = post("reply", parent_id=discussion.id)
    repository.get_post.return_value = discussion
    for item in (discussion, reply, replace(reply, author_id=None)):
        await events.vote_changed(item, uuid4(), None, 1)
    credits.reward_upvote.assert_not_awaited()
    bound.assert_not_awaited()


async def test_acceptance_uses_settlement_and_forwards(world):
    events, _, downstream, credits, driver, policy, _ = world
    question = post()
    answer = post("reply", parent_id=question.id)
    selected = Answer(answer.id, answer.author_id, answer.created_at)
    await events.answer_accepted(question, answer)
    credits.settle_question.assert_awaited_once_with(
        driver,
        policy=policy,
        question_id=question.id,
        asker_id=question.author_id,
        actor_id=question.author_id,
        answers=[selected],
        accepted=selected,
    )
    downstream.answer_accepted.assert_awaited_once_with(question, answer)


async def test_failed_reward_does_not_forward(world):
    events, _, downstream, credits, _, _, _ = world
    credits.reward_post.side_effect = RuntimeError("ledger failed")
    with pytest.raises(RuntimeError, match="ledger failed"):
        await events.post_created(post())
    downstream.post_created.assert_not_awaited()


async def test_bound_credits_read_policy_through_the_callers_session():
    driver = object()
    raw = Mock(driver_connection=driver)
    connection = Mock(get_raw_connection=AsyncMock(return_value=raw))
    rows = Mock()
    rows.tuples.return_value.all.return_value = [("verified_user_post_reward", 6)]
    session = Mock(
        connection=AsyncMock(return_value=connection), execute=AsyncMock(return_value=rows)
    )
    database = Mock(session=Mock(return_value=session))
    events = BoardCreditEvents(database, Mock())

    bound_driver, credits, policy = await events._bound()

    assert bound_driver is driver and credits.pool is driver
    assert policy.verified_user_post_reward == 6
    database.session.assert_called_once_with()
    session.execute.assert_awaited_once()


async def test_reports_are_forwarded_without_credit_writes(world):
    events, _, downstream, _, _, _, bound = world
    report = Mock()
    await events.report_created(report)
    downstream.report_created.assert_awaited_once_with(report)
    bound.assert_not_awaited()
