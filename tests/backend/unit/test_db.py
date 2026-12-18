"""The PostgreSQL connection settings (ADR-0003)."""

import pytest

from app.db import PoolSettings, async_database_url, create_engine


def test_the_compose_url_gets_the_asyncpg_driver():
    url = "postgresql://synapseitu:secret@db:5432/synapseitu"
    assert async_database_url(url) == "postgresql+asyncpg://synapseitu:secret@db:5432/synapseitu"


def test_a_url_with_a_driver_is_switched_to_asyncpg():
    url = "postgresql+psycopg://user:pw@localhost/app"
    assert async_database_url(url) == "postgresql+asyncpg://user:pw@localhost/app"


def test_another_database_is_refused():
    with pytest.raises(ValueError, match="PostgreSQL"):
        async_database_url("sqlite:///app.db")


def test_the_pool_has_bounded_limits_that_the_environment_can_change():
    assert PoolSettings.from_env({}) == PoolSettings(5, 5, 10, 10)
    env = {"DB_POOL_SIZE": "8", "DB_POOL_MAX_OVERFLOW": "2", "DB_POOL_TIMEOUT_SECONDS": "3"}
    assert PoolSettings.from_env(env) == PoolSettings(8, 2, 3, 10)


async def test_the_engine_hides_parameters_and_has_a_bounded_pool():
    """Review of #68: no SQL parameter values in errors or logs. READ COMMITTED is checked
    on a real connection in test_opportunity_storage.py."""
    engine = create_engine("postgresql://u:pw@localhost/app", PoolSettings(3, 1, 2, 4))
    try:
        assert engine.sync_engine.hide_parameters is True
        assert engine.pool.size() == 3
    finally:
        await engine.dispose()
