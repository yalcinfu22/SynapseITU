from dataclasses import replace

import pytest

from app.ai import AISettings
from app.chatbot.runtime import ChatRuntimeConfig
from app.main import create_app


def test_chat_defaults_off():
    assert ChatRuntimeConfig.from_env({"LLM_TIMEOUT_SECONDS": "invalid"}) is None
    assert create_app().state.chat_service is None


@pytest.mark.parametrize(
    "settings",
    [
        replace(AISettings(), llm_base_url="https://external.example/v1"),
        replace(AISettings(), llm_api_key="secret"),
        replace(AISettings(), llm_timeout_s=60),
        replace(AISettings(), llm_max_retries=3),
    ],
)
def test_chat_refuses_unapproved_or_unbounded_model(settings):
    with pytest.raises(ValueError, match="approved local"):
        ChatRuntimeConfig(settings)


def test_chat_needs_postgres():
    with pytest.raises(ValueError, match="PostgreSQL"):
        create_app(chat_config=ChatRuntimeConfig(AISettings()))


async def test_successful_receipts_are_scoped_to_request_content():
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.chatbot.postgres import PostgresConversationStore
    from app.chatbot.service import ChatResult, Outcome
    from app.errors import ApiError

    student, key, conversation = str(uuid4()), str(uuid4()), str(uuid4())
    driver = AsyncMock()
    store = PostgresConversationStore(driver)
    result = ChatResult(Outcome.OK, conversation, "clarify", "en", "Which field?")
    await store.save_receipt(student, conversation, "Hello", key, result)
    args = driver.execute.await_args.args
    driver.fetchrow.return_value = {
        "requested_conversation": args[3],
        "question": args[5],
        "result": args[6],
    }
    assert await store.receipt(student, conversation, "Hello", key) == result
    with pytest.raises(ApiError, match="new request key"):
        await store.receipt(student, conversation, "Changed", key)
