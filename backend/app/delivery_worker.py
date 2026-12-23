"""Opt-in polling worker for the wired in-app notification topics."""

import asyncio
import contextlib
import os
import signal
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.db import create_engine, session_factory
from app.outbox import PostgresOutbox, require_delivery_schema

ENABLE_ENV = "SYNAPSEITU_NOTIFICATION_DELIVERY"
READY_TOPICS = (
    "application.status_changed",
    "application.submitted",
    "board.answer_created",
    "interest.changed",
)
MAX_EVENTS_PER_PASS = 100


@dataclass(frozen=True)
class WorkerConfig:
    database_url: str = field(repr=False)
    interval: float = 30.0

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "WorkerConfig | None":
        if env.get(ENABLE_ENV) != "enabled":
            return None
        database_url = env.get("DATABASE_URL")
        if not database_url:
            raise ValueError("Configure DATABASE_URL for notification delivery.")
        try:
            interval = float(env.get("SYNAPSEITU_NOTIFICATION_INTERVAL", "30"))
        except ValueError:
            raise ValueError("Configure a numeric notification interval.") from None
        if not 1 <= interval <= 3600:
            raise ValueError("Notification interval must be between 1 and 3600 seconds.")
        return cls(database_url, interval)


async def process_once(queue: PostgresOutbox) -> None:
    for _ in range(MAX_EVENTS_PER_PASS):
        if not await queue.process_notification(READY_TOPICS):
            return


async def run(queue: PostgresOutbox, *, stop: asyncio.Event, interval: float) -> None:
    while not stop.is_set():
        try:
            await process_once(queue)
        except Exception as error:  # Driver error details can include private data.
            print(f"notification delivery pass failed: {type(error).__name__}", file=sys.stderr)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), interval)


async def main(argv: Sequence[str] = (), env: Mapping[str, str] | None = None) -> int:
    config = WorkerConfig.from_env(os.environ if env is None else env)
    if config is None:
        return 0
    engine = create_engine(config.database_url)
    try:
        await require_delivery_schema(engine)
        queue = PostgresOutbox(session_factory(engine))
        if "--once" in argv:
            await process_once(queue)
        else:
            stop = asyncio.Event()
            loop = asyncio.get_running_loop()
            for name in ("SIGINT", "SIGTERM"):
                with contextlib.suppress(NotImplementedError, ValueError, AttributeError):
                    loop.add_signal_handler(getattr(signal, name), stop.set)
            await run(queue, stop=stop, interval=config.interval)
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
