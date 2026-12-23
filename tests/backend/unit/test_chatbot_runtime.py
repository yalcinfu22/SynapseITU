import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from app.ai import AISettings
from app.chatbot.runtime import ChatRuntimeConfig, PostgresChat
from app.errors import ApiError
from app.main import create_app


def test_chat_defaults_off():
    assert ChatRuntimeConfig.from_env({"LLM_TIMEOUT_SECONDS": "invalid"}) is None
    assert create_app().state.chat_service is None


@pytest.mark.parametrize(
    "settings",
    [
        replace(AISettings(), llm_base_url="https://external.example/v1"),
        replace(AISettings(), llm_api_key="secret"),
        replace(AISettings(), llm_timeout_s=91),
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
    from uuid import uuid4

    from app.chatbot.postgres import PostgresConversationStore
    from app.chatbot.service import ChatResult, Outcome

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


@pytest.mark.parametrize("host", ["host.docker.internal", "ollama"])
def test_local_compose_host_and_long_timeout(host):
    config = ChatRuntimeConfig.from_env(
        {
            "SYNAPSEITU_CHATBOT_ENABLED": "1",
            "LLM_BASE_URL": f"http://{host}:11434/v1",
            "LLM_TIMEOUT_SECONDS": "90",
        }
    )
    assert config.settings.llm_timeout_s == 90
    assert config.turn_timeout_s == 45


@pytest.mark.parametrize("timeout", ["0", "46", "nan", "inf", "invalid"])
def test_chat_turn_budget_rejects_invalid_values(timeout):
    with pytest.raises(ValueError, match="Invalid chatbot"):
        ChatRuntimeConfig.from_env(
            {
                "SYNAPSEITU_CHATBOT_ENABLED": "1",
                "SYNAPSEITU_CHATBOT_TURN_TIMEOUT_SECONDS": timeout,
            }
        )


def test_chat_turn_budget_is_configurable():
    config = ChatRuntimeConfig.from_env(
        {
            "SYNAPSEITU_CHATBOT_ENABLED": "1",
            "SYNAPSEITU_CHATBOT_TURN_TIMEOUT_SECONDS": "30",
        }
    )
    assert config.turn_timeout_s == 30


def test_chat_refuses_hosted_model_even_with_credentials():
    with pytest.raises(ValueError, match="Invalid chatbot"):
        ChatRuntimeConfig.from_env(
            {
                "SYNAPSEITU_CHATBOT_ENABLED": "1",
                "LLM_BASE_URL": "https://api.anthropic.com/v1/messages",
                "LLM_API_KEY": "test-key",
            }
        )


async def test_excess_turns_are_rejected_before_database_work_and_slots_reopen(monkeypatch):
    runtime = PostgresChat(None, None, None, 45)
    entered = asyncio.Queue()
    release = asyncio.Event()

    async def hold(student_id, *_):
        entered.put_nowait(student_id)
        await release.wait()
        return student_id

    send = AsyncMock(side_effect=hold)
    monkeypatch.setattr(runtime, "_send", send)
    tasks = [asyncio.create_task(runtime.send(str(i), None, "question", "key")) for i in range(3)]
    try:
        for _ in tasks:
            await asyncio.wait_for(entered.get(), timeout=2)
        with pytest.raises(ApiError) as error:
            await runtime.send("overflow", None, "question", "key")
        assert (error.value.status, error.value.code) == (409, "chat_busy")
        assert send.await_count == 3

        tasks[0].cancel()
        with pytest.raises(asyncio.CancelledError):
            await tasks[0]
        replacement = asyncio.create_task(runtime.send("replacement", None, "question", "key"))
        tasks.append(replacement)
        assert await asyncio.wait_for(entered.get(), timeout=2) == "replacement"
        release.set()
        assert await replacement == "replacement"
    finally:
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)

    send.side_effect = RuntimeError("failed turn")
    with pytest.raises(RuntimeError, match="failed turn"):
        await runtime.send("failure", None, "question", "key")
    send.side_effect = None
    send.return_value = "ok"
    assert await runtime.send("retry", None, "question", "key") == "ok"
    assert runtime._active_turns == 0
