"""Explicit runtime composition of the authentication, administration and notification modules.

Nothing here is a default: the modules are mounted only when ``SYNAPSEITU_RUNTIME=enabled`` and
every setting below is present and valid. An invalid enabled configuration raises at startup
(fail closed). Account deletion, the delivery worker, paid boosts and deadline scanning are not
mounted or started here.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.admin.api import create_admin_router
from app.admin.service import SettingsReader
from app.admin.storage import SessionSettings
from app.auth.api import recovery_router, registration_router, session_router
from app.auth.browser import CookieTransport
from app.auth.tokens import AccessTokenConfig
from app.db import AsyncSession
from app.notifications.api import create_notification_router
from app.notifications.service import NotificationService
from app.notifications.storage import PostgresNotifications
from app.outbox import enqueue_notification, enqueue_reset, enqueue_verification


def _hex_key(env: Mapping[str, str], name: str) -> bytes:
    value = env.get(name, "")
    if not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise ValueError(f"Configure {name} with an independent 32-byte hex key.")
    return bytes.fromhex(value)


@dataclass(frozen=True)
class RuntimeConfig:
    database_url: str = field(repr=False)
    tokens: AccessTokenConfig
    recovery_key: bytes = field(repr=False)
    transport: CookieTransport

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "RuntimeConfig | None":
        """``None`` unless explicitly enabled. An enabled but incomplete profile raises."""
        if env.get("SYNAPSEITU_RUNTIME") != "enabled":
            return None
        database_url = env.get("DATABASE_URL", "")
        if not database_url:
            raise ValueError("Configure DATABASE_URL for the enabled runtime.")
        if env.get("SYNAPSEITU_LOCAL_DEVELOPMENT") not in (None, "", "0", "1"):
            raise ValueError("SYNAPSEITU_LOCAL_DEVELOPMENT must be 0 or 1.")
        tokens = AccessTokenConfig(
            _hex_key(env, "SYNAPSEITU_ACCESS_KEY"),
            env.get("SYNAPSEITU_TOKEN_ISSUER", ""),
            env.get("SYNAPSEITU_TOKEN_AUDIENCE", ""),
        )
        keys = (_hex_key(env, "SYNAPSEITU_ACCESS_KEY"), _hex_key(env, "SYNAPSEITU_RECOVERY_KEY"))
        if keys[0] == keys[1]:
            raise ValueError("The access and recovery keys must be independent.")
        transport = CookieTransport(
            env.get("SYNAPSEITU_PUBLIC_ORIGIN", ""),
            env.get("SYNAPSEITU_LOCAL_DEVELOPMENT") == "1",
        )
        return cls(database_url, tokens, keys[1], transport)


def mount_runtime(
    app: FastAPI, sessions: async_sessionmaker[AsyncSession], config: RuntimeConfig
) -> None:
    """Connect the modules through their existing router factories and writers."""
    transport = config.transport
    app.include_router(session_router(transport))
    app.include_router(registration_router(sessions, enqueue_verification, transport))
    app.include_router(recovery_router(sessions, config.recovery_key, enqueue_reset, transport))
    app.include_router(
        create_admin_router(
            sessions, moderation=config.tokens, enqueue_notification=enqueue_notification
        )
    )
    app.include_router(
        create_notification_router(NotificationService(PostgresNotifications(sessions)))
    )
    # The authoritative switch is read on every AI-search request. No service is composed here,
    # so an enabled switch still answers 503 until the AI-search owners supply one.
    app.state.ai_search_switch = SettingsReader(SessionSettings(sessions))
