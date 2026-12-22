import asyncio
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.credits import service
from app.credits.allowance import RESERVATION_LEASE, AllowancePolicy
from app.credits.ledger import CreditError, Transfer
from app.credits.postgres_allowance import PostgresAllowance
from app.credits.service import Answer, CreditSettings, PostgresCredits, boost_recipient


@pytest.mark.parametrize("amount", [0, -1])
def test_transfer_rejects_nonpositive_amount(amount):
    with pytest.raises(CreditError):
        Transfer("event", "test", "alice", "bob", amount)


def test_boost_winner_excludes_asker_and_uses_stable_ties():
    asker, author = uuid4(), uuid4()
    time = datetime(2026, 12, 5, tzinfo=UTC)
    first_id = Answer(UUID(int=1), author, time, 3)
    second_id = Answer(UUID(int=2), author, time, 3)
    later = Answer(uuid4(), author, time + timedelta(seconds=1), 3)
    earlier_low = Answer(uuid4(), author, time - timedelta(seconds=1), 2)
    own = Answer(uuid4(), asker, time, 100)
    assert boost_recipient(asker, [own, second_id, later, earlier_low, first_id]) == first_id
    assert boost_recipient(asker, [own]) is None


def test_credit_settings_reject_invalid_policy_values():
    with pytest.raises(ValidationError):
        CreditSettings(monthly_limit=-1)
    with pytest.raises(ValidationError):
        CreditSettings(extra_cv_adaptor_run_cost=-1)


@pytest.mark.parametrize(
    "operation",
    ["reward_upvote", "reward_profile", "reward_post", "boost_question", "settle_question"],
)
async def test_credit_writes_require_a_caller_transaction(operation):
    asker, author, question = uuid4(), uuid4(), uuid4()
    args = {
        "reward_upvote": {"answer_id": uuid4(), "voter_id": asker, "author_id": author},
        "reward_profile": {"user_id": asker},
        "reward_post": {"post_id": uuid4(), "author_id": author, "verified": True},
        "boost_question": {
            "question_id": question,
            "asker_id": asker,
            "actor_id": asker,
            "request_id": uuid4(),
            "amount": 5,
        },
        "settle_question": {
            "question_id": question,
            "asker_id": asker,
            "actor_id": asker,
            "answers": [],
        },
    }
    connection = MagicMock()
    connection.is_in_transaction.return_value = False
    credits = PostgresCredits(None, None)

    with pytest.raises(CreditError, match="active caller transaction"):
        await getattr(credits, operation)(connection, policy=CreditSettings(), **args[operation])

    connection.is_in_transaction.assert_called_once_with()
    connection.transaction.assert_not_called()
    connection.execute.assert_not_called()


@pytest.mark.parametrize("boost_payout", [0, 5])
async def test_settlement_outbox_keeps_boost_payout_separate_from_reward(monkeypatch, boost_payout):
    asker, answerer, question = uuid4(), uuid4(), uuid4()
    answer = Answer(uuid4(), answerer, datetime.now(UTC))
    transaction = MagicMock()
    connection = SimpleNamespace(
        is_in_transaction=lambda: True,
        transaction=transaction,
        fetchval=AsyncMock(return_value=boost_payout),
        fetch=AsyncMock(),
        execute=AsyncMock(),
    )
    credits = PostgresCredits(None, None)
    monkeypatch.setattr(
        credits, "_question", AsyncMock(return_value={"closed": False, "escrow_key": "escrow"})
    )
    monkeypatch.setattr(service, "user_account", AsyncMock(return_value="answerer"))
    monkeypatch.setattr(service, "post_transfer", AsyncMock())
    monkeypatch.setattr(service, "_reward", AsyncMock(return_value=5))

    await credits.settle_question(
        connection,
        policy=CreditSettings(),
        question_id=question,
        asker_id=asker,
        actor_id=asker,
        answers=[answer],
        accepted=answer,
    )

    [outbox_write] = [
        call.args
        for call in connection.execute.await_args_list
        if call.args[0].startswith("INSERT INTO credit_notification_outbox")
    ]
    assert outbox_write[1:] == (
        f"question-settled:{question}",
        answerer,
        question,
        boost_payout + 5,
        boost_payout,
    )


def test_allowance_uses_live_admin_policy_including_zero_cost():
    async def scenario():
        parameters = SimpleNamespace(**CreditSettings().model_dump())
        reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=parameters))
        credits = PostgresCredits(None, reader)
        assert (await credits.allowance_policy()).monthly_limit == 10
        parameters.monthly_limit = 0
        parameters.extra_cv_adaptor_run_cost = 0
        parameters.cv_adaptor_enabled = False
        policy = await credits.allowance_policy()
        assert policy.monthly_limit == policy.extra_cv_adaptor_run_cost == 0
        assert not policy.cv_adaptor_enabled

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("occupied", "balance", "enabled", "expected_remaining", "expected_purchase"),
    [
        (None, 10, True, 1, False),
        (1, 9, True, 0, False),
        (1, 10, True, 0, True),
        (2, 10, False, 0, False),
    ],
)
def test_postgres_options_count_reservations_and_apply_credit_policy(
    occupied, balance, enabled, expected_remaining, expected_purchase
):
    async def scenario():
        student = uuid4()
        connection = SimpleNamespace(fetchval=AsyncMock(return_value=occupied))
        policy = AllowancePolicy(
            monthly_limit=1, extra_cv_adaptor_run_cost=10, cv_adaptor_enabled=enabled
        )
        balance_reader = AsyncMock(return_value=balance)
        now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
        allowance = PostgresAllowance(
            connection,
            AsyncMock(return_value=policy),
            balance_reader,
            lambda: date(2026, 12, 6),
            lambda: now,
        )

        options = await allowance.options(str(student))

        assert options.remaining_runs == expected_remaining
        assert options.can_buy_extra_cv_adaptor_run is expected_purchase
        balance_reader.assert_awaited_once_with(str(student))
        query, user_id, month, at, lease = connection.fetchval.await_args.args
        # Used runs, and the reservations that are younger than the lease.
        assert "used_count" in query and "reserved_at >" in query
        assert (user_id, month, at, lease) == (student, date(2026, 12, 1), now, RESERVATION_LEASE)

    asyncio.run(scenario())
