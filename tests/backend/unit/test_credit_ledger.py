import asyncio
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.credits.allowance import AllowancePolicy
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
        allowance = PostgresAllowance(
            connection, AsyncMock(return_value=policy), balance_reader, lambda: date(2026, 12, 6)
        )

        options = await allowance.options(str(student))

        assert options.remaining_runs == expected_remaining
        assert options.can_buy_extra_cv_adaptor_run is expected_purchase
        balance_reader.assert_awaited_once_with(str(student))
        query, user_id, month = connection.fetchval.await_args.args
        assert "reserved_count::bigint + used_count" in query
        assert (user_id, month) == (student, date(2026, 12, 1))

    asyncio.run(scenario())
