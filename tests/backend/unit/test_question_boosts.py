from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.boards.models import Post
from app.boards.repository import InMemoryBoardRepository
from app.credits.ledger import InsufficientCredits
from app.credits.question_boosts import QuestionBoosts
from app.credits.service import CreditSettings, boost_recipient
from app.errors import ApiError

NOW = datetime.now(UTC)


@pytest.fixture
async def world(monkeypatch):
    asker = CurrentUser(uuid4(), "student", True)
    repo = InMemoryBoardRepository()
    question = Post(
        uuid4(),
        uuid4(),
        asker.id,
        "student",
        None,
        "question",
        "open",
        "Question",
        "Body",
        "visible",
        NOW,
        NOW,
    )
    await repo.add_post(question)
    driver = Mock(fetchval=AsyncMock(return_value=5))
    credits = Mock(
        balance=AsyncMock(return_value=20), boost_question=AsyncMock(), settle_question=AsyncMock()
    )
    policy = CreditSettings()
    database = Mock(transaction=repo.transaction)
    bound = AsyncMock(return_value=(driver, credits, policy))
    monkeypatch.setattr("app.credits.question_boosts.bound_credits", bound)
    return QuestionBoosts(database, repo), repo, asker, question, credits, bound


async def test_only_verified_asker_can_manage(world):
    service, _, asker, question, _, bound = world
    for actor in (
        CurrentUser(uuid4(), "student", True),
        CurrentUser(asker.id, "student", False),
        CurrentUser(asker.id, "student", True, True),
    ):
        with pytest.raises(ApiError) as err:
            await service.boost(actor, question.id, uuid4(), 5)
        assert err.value.status == 403
    bound.assert_not_awaited()


async def test_boost_preserves_authoritative_key_and_amount(world):
    service, _, asker, question, credits, bound = world
    key = uuid4()
    result = await service.boost(asker, question.id, key, 5)
    driver, _, policy = bound.return_value
    credits.boost_question.assert_awaited_once_with(
        driver,
        policy=policy,
        question_id=question.id,
        asker_id=asker.id,
        actor_id=asker.id,
        request_id=key,
        amount=5,
    )
    assert result.balance == 20 and result.held_credits == 5


async def test_insufficient_credits_is_a_controlled_conflict(world):
    service, _, asker, question, credits, _ = world
    credits.boost_question.side_effect = InsufficientCredits("no funds")
    with pytest.raises(ApiError) as err:
        await service.boost(asker, question.id, uuid4(), 5)
    assert err.value.code == "insufficient_credits"


async def test_closure_uses_positive_votes_not_net_score_and_excludes_invalid_replies(world):
    service, repo, asker, question, credits, _ = world

    def reply(author, offset=0, visibility="visible"):
        created = NOW + timedelta(seconds=offset)
        return Post(
            uuid4(),
            question.board_id,
            author,
            "student",
            question.id,
            "reply",
            None,
            None,
            "Answer",
            visibility,
            created,
            created,
        )

    first, second = reply(uuid4()), reply(uuid4(), 1)
    for item in (first, second, reply(asker.id), reply(None), reply(uuid4(), visibility="hidden")):
        await repo.add_post(item)
    for _ in range(2):
        await repo.set_vote(first.id, uuid4(), 1, NOW)
    for _ in range(3):
        await repo.set_vote(first.id, uuid4(), -1, NOW)
    await repo.set_vote(second.id, uuid4(), 1, NOW)
    result = await service.close(asker, question.id)
    answers = credits.settle_question.await_args.kwargs["answers"]
    assert {a.id for a in answers} == {first.id, second.id}
    assert boost_recipient(asker.id, answers).id == first.id
    assert result.closed
    assert (await repo.get_post(question.id)).question_state == "closed"
    await service.close(asker, question.id)
    credits.settle_question.assert_awaited_once()
    with pytest.raises(ApiError) as err:
        await service.boost(asker, question.id, uuid4(), 5)
    assert err.value.code == "question_closed"


async def test_closed_question_cannot_accept_or_receive_reply(world):
    from app.boards.schemas import AnswerAccept, ReplyCreate
    from app.boards.service import BoardService

    service, repo, asker, question, _, _ = world
    await service.close(asker, question.id)
    boards = BoardService(repo)
    with pytest.raises(ApiError) as err:
        await boards.accept_answer(asker, question.id, AnswerAccept(answer_id=uuid4()))
    assert err.value.code == "question_closed"
    with pytest.raises(ApiError) as err:
        await boards.reply(asker, question.id, ReplyCreate(body="No longer open"))
    assert err.value.code == "question_closed"
