"""The PostgreSQL connection settings (ADR-0003)."""

import pytest

from app.db import async_database_url


def test_the_compose_url_gets_the_asyncpg_driver():
    url = "postgresql://synapseitu:secret@db:5432/synapseitu"
    assert async_database_url(url) == "postgresql+asyncpg://synapseitu:secret@db:5432/synapseitu"


def test_a_url_with_a_driver_is_switched_to_asyncpg():
    url = "postgresql+psycopg://user:pw@localhost/app"
    assert async_database_url(url) == "postgresql+asyncpg://user:pw@localhost/app"


def test_another_database_is_refused():
    with pytest.raises(ValueError, match="PostgreSQL"):
        async_database_url("sqlite:///app.db")
