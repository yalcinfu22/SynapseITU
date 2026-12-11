"""Delivery worker: bounded passes over the durable outbox with explicit dependencies.

Disabled unless ``SYNAPSEITU_DELIVERY_WORKER=enabled``. Each outbox step owns its own short
transactions (claims commit before hand-off, mail is sent outside any transaction), so a pass
holds no database transaction across SMTP or storage I/O.
"""

import asyncio
import contextlib
import os
import re
import signal
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.recovery import PasswordRecovery, ResetDeliveryIntent
from app.auth.storage import SqlAuthRepository
from app.db import AsyncSession, create_engine, session_factory
from app.errors import ApiError
from app.mailer import Mailer, MailNotSubmittedError, SmtpConfig, SmtpMailer
from app.notifications.boost_bridge import forward_paid_boost
from app.outbox import PostgresOutbox, RetryBeforeSend

# Each producer must already supply a validated, authoritative recipient and event identity.
READY_TOPICS = (
    "application.status_changed",
    "board.answer_created",
    "interest.changed",
    "moderation.outcome",
)
_ORIGIN = re.compile(
    r"https://[a-z0-9.-]+(:[0-9]{1,5})?|http://(localhost|127\.0\.0\.1)(:[0-9]{1,5})?"
)


class WorkerDisabled(Exception):
    """The worker was not explicitly enabled."""


def _hex_key(env: Mapping[str, str], name: str) -> bytes:
    value = env.get(name, "")
    if not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise ValueError(f"Configure {name} with an independent 32-byte hex key.")
    return bytes.fromhex(value)


@dataclass(frozen=True)
class WorkerConfig:
    database_url: str = field(repr=False)
    recovery_key: bytes = field(repr=False)
    origin: str
    smtp: SmtpConfig
    paid_boosts: bool = False
    interval: float = 30.0

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "WorkerConfig":
        if env.get("SYNAPSEITU_DELIVERY_WORKER") != "enabled":
            raise WorkerDisabled("Set SYNAPSEITU_DELIVERY_WORKER=enabled to run the worker.")
        database_url = env.get("DATABASE_URL", "")
        origin = env.get("SYNAPSEITU_PUBLIC_ORIGIN", "")
        if not database_url or not _ORIGIN.fullmatch(origin):
            raise ValueError("Configure DATABASE_URL and an origin without path or credentials.")
        try:
            port = int(env.get("SMTP_PORT", ""))
            interval = float(env.get("SYNAPSEITU_DELIVERY_INTERVAL", "30"))
        except ValueError:
            raise ValueError("Configure numeric SMTP_PORT and delivery interval.") from None
        if not 1 <= interval <= 3600:
            raise ValueError("The delivery interval must be between 1 and 3600 seconds.")
        security = env.get("SMTP_SECURITY", "")
        if security not in ("tls", "starttls", "mailpit"):
            raise ValueError("Configure SMTP_SECURITY as tls, starttls or mailpit.")
        smtp = SmtpConfig(
            env.get("SMTP_HOST", ""),
            port,
            env.get("SMTP_SENDER", ""),
            security,  # type: ignore[arg-type]
            env.get("SMTP_USERNAME") or None,
            env.get("SMTP_PASSWORD") or None,
        )
        return cls(
            database_url,
            _hex_key(env, "SYNAPSEITU_RECOVERY_KEY"),
            origin,
            smtp,
            env.get("SYNAPSEITU_DELIVERY_PAID_BOOSTS") == "1",
            interval,
        )


async def process_once(
    sessions: async_sessionmaker[AsyncSession],
    recovery_key: bytes,
    mailer: Mailer,
    *,
    origin: str,
    paid_boosts: bool = False,
) -> None:
    queue = PostgresOutbox(sessions)

    async def reset(_event_key: str, intent: ResetDeliveryIntent) -> None:
        try:
            async with sessions() as db:
                delivery = await PasswordRecovery(
                    SqlAuthRepository(db), recovery_key
                ).prepare_delivery(intent)
        except ApiError as error:
            if error.code != "auth_unavailable":
                raise
            raise RetryBeforeSend from None
        if delivery is None:
            return
        try:
            await mailer.send(
                delivery.email,
                "Reset your SynapseITU password",
                f"Open this link to choose a new password:\n{origin}/reset-password#token={delivery.token}",
            )
        except MailNotSubmittedError:
            pass
        else:
            return
        raise RetryBeforeSend

    await queue.process_notification(READY_TOPICS)
    await queue.process_reset(reset)
    if paid_boosts:
        await forward_paid_boost(sessions)
        await queue.process_notification(("boost.settled",))


async def run(
    sessions: async_sessionmaker[AsyncSession],
    recovery_key: bytes,
    mailer: Mailer,
    *,
    origin: str,
    stop: asyncio.Event,
    interval: float,
    paid_boosts: bool = False,
) -> None:
    """Repeat bounded passes until ``stop`` is set. A failed pass is retried on the next tick."""
    while not stop.is_set():
        try:
            await process_once(
                sessions, recovery_key, mailer, origin=origin, paid_boosts=paid_boosts
            )
        except Exception as error:  # Driver text can hold private data: log the type only.
            print(f"delivery pass failed: {type(error).__name__}", file=sys.stderr)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), interval)


async def main(argv: Sequence[str] = (), env: Mapping[str, str] | None = None) -> int:
    try:
        config = WorkerConfig.from_env(os.environ if env is None else env)
    except WorkerDisabled as disabled:
        print(disabled, file=sys.stderr)
        return 0
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for name in ("SIGINT", "SIGTERM"):
        with contextlib.suppress(NotImplementedError, ValueError, AttributeError):
            loop.add_signal_handler(getattr(signal, name), stop.set)
    engine = create_engine(config.database_url)
    try:
        sessions = session_factory(engine)
        mailer = SmtpMailer(config.smtp)
        if "--once" in argv:
            await process_once(
                sessions,
                config.recovery_key,
                mailer,
                origin=config.origin,
                paid_boosts=config.paid_boosts,
            )
        else:
            await run(
                sessions,
                config.recovery_key,
                mailer,
                origin=config.origin,
                stop=stop,
                interval=config.interval,
                paid_boosts=config.paid_boosts,
            )
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
