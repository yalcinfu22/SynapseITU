"""Opt-in chatbot composition over the authoritative catalogue, allowance and settings.

The demo candidate serializes chat turns per student in PostgreSQL. Messages, quota
and successful idempotency receipts commit together; provider failures keep the
question and release its reservation. A bounded turn holds a database connection.
"""

import math
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace

import asyncpg
import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.admin.service import SettingsReader
from app.ai import AISettings, LLMGateway
from app.ai.llm import OpenAICompatibleChatBackend
from app.ai_search.ports import ReservationAlreadyClaimed
from app.chatbot.anthropic import ANTHROPIC_URL, AnthropicChatBackend
from app.chatbot.postgres import PostgresConversationStore, parse_id
from app.chatbot.service import ChatService, ChatUnavailable, ConversationNotFound, Outcome
from app.chatbot_tools.ports import RecordLink, UniversityRecord
from app.chatbot_tools.tools import ChatbotTools
from app.credits.postgres_allowance import PostgresAllowance
from app.credits.profile_runtime import BoundSettings
from app.credits.service import PostgresCredits
from app.db import Database, RollbackOnly
from app.errors import ApiError
from app.university_import.chatbot_store import PostgresUniversityRecords


@dataclass(frozen=True)
class ChatRuntimeConfig:
    settings: AISettings
    transport: httpx.MockTransport | None = field(default=None, repr=False)

    provider: str = "local"
    hosted_approved: bool = False
    turn_timeout_s: float = 45.0

    def __post_init__(self):
        local = (
            self.provider == "local"
            and self.settings.llm_base_url
            in (
                "http://127.0.0.1:11434/v1",
                "http://localhost:11434/v1",
                "http://host.docker.internal:11434/v1",
                "http://ollama:11434/v1",
            )
            and not self.settings.llm_api_key
        )
        hosted = (
            self.provider == "anthropic"
            and self.hosted_approved
            and self.settings.llm_base_url == ANTHROPIC_URL
            and bool(self.settings.llm_api_key.strip())
        )
        if (
            not (local or hosted)
            or not self.settings.llm_model.strip()
            or not math.isfinite(self.settings.llm_timeout_s)
            or not 0 < self.settings.llm_timeout_s <= 90
            or not math.isfinite(self.turn_timeout_s)
            or not 0 < self.turn_timeout_s <= 45
            or not 0 <= self.settings.llm_max_retries <= 2
            or (self.transport is not None and type(self.transport) is not httpx.MockTransport)
        ):
            raise ValueError(
                "Chatbot requires an approved local or hosted model and bounded settings."
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        env = os.environ if env is None else env
        enabled = env.get("SYNAPSEITU_CHATBOT_ENABLED", "0")
        if enabled == "0":
            return None
        if enabled != "1":
            raise ValueError("SYNAPSEITU_CHATBOT_ENABLED must be 0 or 1.")
        try:
            settings = AISettings.from_env(env)
            provider = env.get("SYNAPSEITU_CHATBOT_PROVIDER", "local")
            approved = env.get("SYNAPSEITU_CHATBOT_HOSTED_APPROVED", "0") == "1"
            if provider == "anthropic":
                settings = replace(
                    settings,
                    llm_base_url=ANTHROPIC_URL,
                    llm_model=env.get("SYNAPSEITU_CHATBOT_ANTHROPIC_MODEL", ""),
                    llm_api_key=env.get("ANTHROPIC_API_KEY", ""),
                )
            return cls(
                settings,
                provider=provider,
                hosted_approved=approved,
                turn_timeout_s=float(env.get("SYNAPSEITU_CHATBOT_TURN_TIMEOUT_SECONDS", "45")),
            )
        except (ValueError, TypeError, OverflowError):
            raise ValueError("Invalid chatbot configuration.") from None


class PostgresChat:
    def __init__(
        self, database: Database, opportunities, gateway: LLMGateway, turn_timeout_s: float
    ):
        self.database = database
        self.opportunities = opportunities
        self.gateway = gateway
        self.turn_timeout_s = turn_timeout_s

    @asynccontextmanager
    async def service(
        self, student_id: str, *, read_only: bool = False
    ) -> AsyncIterator[ChatService]:
        try:
            async with self.database.transaction():
                session = self.database.session()
                await session.execute(text("SET LOCAL lock_timeout = '3s'"))
                connection = await session.connection()
                raw = await connection.get_raw_connection()
                driver = raw.driver_connection
                # Recheck live authorization and serialize all turns of this student across
                # workers before touching quota. NO KEY UPDATE permits unrelated FK inserts;
                # NOWAIT still rejects concurrent turns and account writes remain serialized.
                query = "SELECT role,verified_at,suspended_at FROM users WHERE id=$1"
                if not read_only:
                    query += " FOR NO KEY UPDATE NOWAIT"
                row = await driver.fetchrow(
                    query,
                    parse_id(student_id),
                )
                if (
                    row is None
                    or row["role"] != "student"
                    or row["verified_at"] is None
                    or row["suspended_at"] is not None
                ):
                    raise ApiError(403, "forbidden", "An active verified student is required.")
                settings = SettingsReader(BoundSettings(session))
                credits = PostgresCredits(driver, settings)
                allowance = PostgresAllowance(driver, credits.allowance_policy, credits.balance)
                catalogue = PostgresUniversityRecords(
                    driver, UniversityRecord.model_validate, RecordLink.model_validate
                )
                yield ChatService(
                    gateway=self.gateway,
                    tools=ChatbotTools(self.opportunities, catalogue),
                    store=PostgresConversationStore(driver),
                    switch=settings,
                    allowance=allowance,
                    turn_timeout_s=self.turn_timeout_s,
                )
        except asyncpg.LockNotAvailableError as err:
            raise ApiError(
                409, "chat_busy", "A request is already in progress. Try again."
            ) from err

        except ReservationAlreadyClaimed as err:
            raise ApiError(
                409, "chat_busy", "A request is already in progress. Try again."
            ) from err
        except (asyncpg.PostgresError, SQLAlchemyError, RollbackOnly) as err:
            raise ApiError(
                503, "chat_unavailable", "The assistant is temporarily unavailable."
            ) from err

    async def start(self, student_id: str):
        async with self.service(student_id) as chat:
            return await chat.start(student_id)

    async def history(self, student_id: str, conversation_id: str):
        async with self.service(student_id, read_only=True) as chat:
            return await chat.history(student_id, conversation_id)

    async def send(self, student_id: str, conversation_id: str | None, question: str, key: str):
        failure = None
        async with self.service(student_id) as chat:
            if conversation_id is not None:
                if await chat.store.owner(conversation_id) != student_id:
                    raise ConversationNotFound(conversation_id)
                conversation_id = str(parse_id(conversation_id))
            cached = await chat.store.receipt(student_id, conversation_id, question, key)
            if cached is not None:
                return cached
            # Expected provider failures commit the saved question and released reservation.
            # Unexpected failures roll back all side effects, including the quota write.
            try:
                result = await chat.send(student_id, conversation_id, question, key)
            except ChatUnavailable as err:
                failure = err
            else:
                if result.outcome == Outcome.OK:
                    await chat.store.save_receipt(
                        student_id, conversation_id, question, key, result
                    )
                return result
        if failure is not None:
            raise failure
        raise RuntimeError("Chat turn ended without a result")


@asynccontextmanager
async def open_chat_runtime(config: ChatRuntimeConfig, database: Database, opportunities):
    async with database.transaction():
        await database.session().execute(text("SELECT id FROM conversations LIMIT 0"))
        await database.session().execute(text("SELECT id FROM chat_messages LIMIT 0"))
        await database.session().execute(text("SELECT request_id FROM chat_turn_receipts LIMIT 0"))
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, transport=config.transport
    ) as client:
        backend = (
            AnthropicChatBackend(config.settings, client=client)
            if config.provider == "anthropic"
            else OpenAICompatibleChatBackend(config.settings, client=client)
        )
        gateway = LLMGateway(
            backend,
            timeout_s=config.settings.llm_timeout_s,
            max_retries=config.settings.llm_max_retries,
        )
        yield PostgresChat(database, opportunities, gateway, config.turn_timeout_s)
