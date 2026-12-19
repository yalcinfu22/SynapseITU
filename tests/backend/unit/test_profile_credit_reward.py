from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.credits.ledger import CreditError
from app.credits.profile_reward import profile_reward_factory
from app.credits.service import CreditSettings, PostgresCredits


async def test_profile_factory_only_reads_credit_settings_when_awarding():
    session = SimpleNamespace(connection=AsyncMock())
    settings = AsyncMock(return_value=CreditSettings(profile_completion_reward=22))
    credits = SimpleNamespace(settings=AsyncMock(), reward_profile=AsyncMock())
    bind_reader = Mock(return_value=SimpleNamespace(credit_parameters=settings))
    adapter = await profile_reward_factory(credits, policy_reader_for_session=bind_reader)(session)

    bind_reader.assert_called_once_with(session)

    settings.assert_not_awaited()
    session.connection.assert_not_awaited()

    driver_connection = SimpleNamespace(is_in_transaction=lambda: True)
    raw = SimpleNamespace(driver_connection=driver_connection)
    connection = SimpleNamespace(get_raw_connection=AsyncMock(return_value=raw))
    session.connection.return_value = connection
    user_id = uuid4()

    await adapter.reward_profile(user_id)

    settings.assert_awaited_once_with()
    credits.settings.assert_not_awaited()
    credits.reward_profile.assert_awaited_once_with(
        driver_connection, policy=settings.return_value, user_id=user_id
    )


async def test_profile_adapter_does_not_open_its_own_database_transaction():
    driver_connection = SimpleNamespace(is_in_transaction=lambda: False, transaction=AsyncMock())
    connection = SimpleNamespace(
        get_raw_connection=AsyncMock(
            return_value=SimpleNamespace(driver_connection=driver_connection)
        )
    )
    session = SimpleNamespace(connection=AsyncMock(return_value=connection))
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=CreditSettings()))
    adapter = await profile_reward_factory(
        PostgresCredits(None, reader), policy_reader_for_session=lambda _: reader
    )(session)

    with pytest.raises(CreditError, match="active caller transaction"):
        await adapter.reward_profile(uuid4())

    driver_connection.transaction.assert_not_called()
    reader.credit_parameters.assert_not_awaited()
