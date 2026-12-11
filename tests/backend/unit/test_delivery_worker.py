import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import delivery_worker
from app.auth.recovery import ResetDeliveryIntent
from app.delivery_worker import WorkerConfig, WorkerDisabled
from app.errors import ApiError
from app.mailer import MailDeliveryError, MailNotSubmittedError
from app.outbox import RetryBeforeSend

KEY = "ab" * 32
ENV = {
    "SYNAPSEITU_DELIVERY_WORKER": "enabled",
    "DATABASE_URL": "postgresql://u:p@db/app",
    "SYNAPSEITU_PUBLIC_ORIGIN": "https://synapse.example",
    "SYNAPSEITU_RECOVERY_KEY": KEY,
    "SMTP_HOST": "smtp.example",
    "SMTP_PORT": "465",
    "SMTP_SENDER": "noreply@synapse.example",
    "SMTP_SECURITY": "tls",
}


def test_disabled_unless_explicitly_enabled():
    for env in ({}, {**ENV, "SYNAPSEITU_DELIVERY_WORKER": "1"}):
        with pytest.raises(WorkerDisabled):
            WorkerConfig.from_env(env)


def test_config_is_explicit_and_hides_secrets():
    config = WorkerConfig.from_env(ENV | {"SMTP_USERNAME": "u", "SMTP_PASSWORD": "pw"})
    assert config.origin == "https://synapse.example" and not config.paid_boosts
    assert config.recovery_key == bytes.fromhex(KEY) and config.interval == 30
    assert "postgresql" not in repr(config) and KEY not in repr(config) and "pw" not in repr(config)
    assert WorkerConfig.from_env(ENV | {"SYNAPSEITU_DELIVERY_PAID_BOOSTS": "1"}).paid_boosts


@pytest.mark.parametrize(
    "change",
    [
        {"SYNAPSEITU_PUBLIC_ORIGIN": "http://synapse.example"},
        {"SYNAPSEITU_PUBLIC_ORIGIN": "https://synapse.example/path"},
        {"SYNAPSEITU_PUBLIC_ORIGIN": "https://user@synapse.example"},
        {"SYNAPSEITU_RECOVERY_KEY": "short"},
        {"DATABASE_URL": ""},
        {"SMTP_PORT": "x"},
        {"SMTP_SECURITY": "plain"},
        {"SYNAPSEITU_DELIVERY_INTERVAL": "0"},
        {"SMTP_SENDER": "not a mailbox"},
    ],
)
def test_invalid_configuration_is_rejected(change):
    with pytest.raises(ValueError):
        WorkerConfig.from_env(ENV | change)


def test_loopback_http_origin_is_allowed_for_local_review():
    config = WorkerConfig.from_env(ENV | {"SYNAPSEITU_PUBLIC_ORIGIN": "http://localhost:3000"})
    assert config.origin == "http://localhost:3000"


async def reset_handler(monkeypatch, mailer, delivery=None, error=None):
    queue = SimpleNamespace(process_notification=AsyncMock(), process_reset=AsyncMock())
    monkeypatch.setattr(delivery_worker, "PostgresOutbox", lambda _: queue)

    class Recovery:
        def __init__(self, *_): ...

        async def prepare_delivery(self, intent):
            if error:
                raise error
            return delivery

    monkeypatch.setattr(delivery_worker, "PasswordRecovery", Recovery)
    monkeypatch.setattr(delivery_worker, "SqlAuthRepository", lambda db: db)

    @asynccontextmanager
    async def session():
        yield object()

    await delivery_worker.process_once(session, b"k", mailer, origin="https://synapse.example")
    queue.process_notification.assert_awaited_once_with(delivery_worker.READY_TOPICS)
    return queue.process_reset.await_args.args[0]


INTENT = ResetDeliveryIntent.__new__(ResetDeliveryIntent)


async def test_reset_link_uses_the_configured_origin_and_sends_after_the_read(monkeypatch):
    mailer = AsyncMock()
    handler = await reset_handler(
        monkeypatch, mailer, SimpleNamespace(email="s@example.edu", token="tok")
    )
    await handler("key", INTENT)
    to, subject, text = mailer.send.await_args.args
    assert to == "s@example.edu" and "https://synapse.example/reset-password#token=tok" in text


async def test_expired_reset_sends_nothing(monkeypatch):
    mailer = AsyncMock()
    await (await reset_handler(monkeypatch, mailer, None))("key", INTENT)
    mailer.send.assert_not_awaited()


async def test_pre_submission_failure_retries_but_uncertain_outcome_propagates(monkeypatch):
    delivery = SimpleNamespace(email="s@example.edu", token="tok")
    mailer = AsyncMock()
    mailer.send.side_effect = MailNotSubmittedError("busy")
    with pytest.raises(RetryBeforeSend):
        await (await reset_handler(monkeypatch, mailer, delivery))("key", INTENT)
    mailer.send.side_effect = MailDeliveryError("unknown")
    with pytest.raises(MailDeliveryError) as uncertain:
        await (await reset_handler(monkeypatch, mailer, delivery))("key", INTENT)
    assert not isinstance(uncertain.value, RetryBeforeSend)


async def test_storage_outage_retries_other_api_errors_propagate(monkeypatch):
    mailer = AsyncMock()
    unavailable = ApiError(503, "auth_unavailable", "x")
    with pytest.raises(RetryBeforeSend):
        await (await reset_handler(monkeypatch, mailer, error=unavailable))("key", INTENT)
    with pytest.raises(ApiError):
        await (await reset_handler(monkeypatch, mailer, error=ApiError(403, "forbidden", "x")))(
            "key", INTENT
        )
    mailer.send.assert_not_awaited()


async def test_run_stops_promptly_and_survives_a_failed_pass(monkeypatch, capsys):
    stop = asyncio.Event()
    calls = []

    async def once(*_args, **kwargs):
        calls.append(kwargs["origin"])
        if len(calls) == 1:
            raise RuntimeError("private driver text")
        stop.set()

    monkeypatch.setattr(delivery_worker, "process_once", once)
    await asyncio.wait_for(
        delivery_worker.run(
            None, b"k", AsyncMock(), origin="https://o.test", stop=stop, interval=0.01
        ),
        2,
    )
    assert len(calls) == 2
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "private" not in err


async def test_main_without_enablement_opens_nothing(monkeypatch):
    engine = AsyncMock()
    monkeypatch.setattr(delivery_worker, "create_engine", lambda *_: engine)
    assert await delivery_worker.main((), {}) == 0
    engine.dispose.assert_not_awaited()


async def test_main_disposes_the_engine_after_one_pass_or_failure(monkeypatch):
    engine = AsyncMock()
    monkeypatch.setattr(delivery_worker, "create_engine", lambda *_: engine)
    monkeypatch.setattr(delivery_worker, "session_factory", lambda _: object())
    once = AsyncMock()
    monkeypatch.setattr(delivery_worker, "process_once", once)
    assert await delivery_worker.main(("--once",), ENV) == 0
    assert once.await_args.kwargs["origin"] == "https://synapse.example"
    engine.dispose.assert_awaited_once()
    once.side_effect = RuntimeError
    with pytest.raises(RuntimeError):
        await delivery_worker.main(("--once",), ENV)
    assert engine.dispose.await_count == 2
