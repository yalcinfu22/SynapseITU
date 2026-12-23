"""Notification-only adaptations of the original worker tests."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app import delivery_worker
from app.outbox import PostgresOutbox


async def test_main_without_enablement_opens_nothing(monkeypatch):
    def unexpected_engine(_):
        pytest.fail("Disabled worker opened a database engine")

    monkeypatch.setattr(delivery_worker, "create_engine", unexpected_engine)
    assert await delivery_worker.main(("--once",), {}) == 0


@pytest.mark.parametrize("interval", ["invalid", "0", "3601", "nan"])
def test_worker_rejects_invalid_intervals(interval):
    with pytest.raises(ValueError, match="interval"):
        delivery_worker.WorkerConfig.from_env(
            {
                delivery_worker.ENABLE_ENV: "enabled",
                "DATABASE_URL": "postgresql://example.test/test",
                "SYNAPSEITU_NOTIFICATION_INTERVAL": interval,
            }
        )


async def test_drain_is_bounded_and_only_dispatches_wired_topics():
    queue = AsyncMock(spec=PostgresOutbox)
    queue.process_notification.return_value = True
    await delivery_worker.process_once(queue)
    assert queue.process_notification.await_count == delivery_worker.MAX_EVENTS_PER_PASS
    queue.process_notification.assert_awaited_with(
        (
            "application.status_changed",
            "application.submitted",
            "board.answer_created",
            "interest.changed",
        )
    )


async def test_run_survives_a_failed_pass_without_logging_payload(monkeypatch, capsys):
    stop = asyncio.Event()

    async def stop_after_retry(_):
        stop.set()

    process = AsyncMock(side_effect=[RuntimeError("private payload"), None])

    async def process_and_stop(queue):
        await process(queue)
        await stop_after_retry(queue)

    monkeypatch.setattr(delivery_worker, "process_once", process_and_stop)
    await asyncio.wait_for(delivery_worker.run(AsyncMock(), stop=stop, interval=0.01), 2)
    assert process.await_count == 2
    assert capsys.readouterr().err == "notification delivery pass failed: RuntimeError\n"
