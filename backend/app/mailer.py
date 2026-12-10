"""Shared asynchronous SMTP adapter. Durable jobs own retry and delivery state."""

import asyncio
import math
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from threading import BoundedSemaphore
from typing import Literal, Protocol


class Mailer(Protocol):
    async def send(self, to: str, subject: str, text: str) -> None: ...


class MailDeliveryError(Exception):
    """SMTP failed or its outcome is unknown. Safe for job error classification."""


class MailNotSubmittedError(MailDeliveryError):
    """An SMTP attempt failed before the message could have been submitted."""


def _mailbox(value: str) -> bool:
    if (
        not isinstance(value, str)
        or not value.isascii()
        or not value.isprintable()
        or len(value) > 254
    ):
        return False
    try:
        address = Address(addr_spec=value)
        return bool(address.username and address.domain and address.addr_spec == value)
    except (ValueError, HeaderParseError, IndexError):
        return False


@dataclass(frozen=True, repr=False)
class SmtpConfig:
    host: str
    port: int
    sender: str
    security: Literal["tls", "starttls", "mailpit"]
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    timeout: float = 10

    def __post_init__(self) -> None:
        if (
            not isinstance(self.host, str)
            or not self.host
            or not self.host.isascii()
            or any(c.isspace() for c in self.host)
            or not self.host.isprintable()
        ):
            raise ValueError("Invalid SMTP host.")
        if type(self.port) is not int or not 1 <= self.port <= 65535 or not _mailbox(self.sender):
            raise ValueError("Invalid SMTP port or sender.")
        if (
            type(self.timeout) not in (float, int)
            or not math.isfinite(self.timeout)
            or not 0 < self.timeout <= 60
        ):
            raise ValueError("SMTP socket timeout must be between zero and 60 seconds.")
        if (self.username is None) != (self.password is None) or any(
            value is not None
            and (
                not isinstance(value, str)
                or not value
                or not value.isascii()
                or not value.isprintable()
            )
            for value in (self.username, self.password)
        ):
            raise ValueError("Configure both SMTP credentials or neither.")
        if self.security == "mailpit":
            if (
                self.host not in {"mailpit", "localhost", "127.0.0.1", "::1"}
                or self.port != 1025
                or self.username is not None
            ):
                raise ValueError("Plaintext SMTP is restricted to the local Mailpit profile.")
        elif self.security not in {"tls", "starttls"}:
            raise ValueError("Configure verified TLS or mandatory STARTTLS.")


# Cancellation of a job must not admit extra SMTP operations still running in threads.
_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="smtp")
_slots = BoundedSemaphore(4)


class SmtpMailer:
    def __init__(self, config: SmtpConfig):
        self.config = config

    async def send(self, to: str, subject: str, text: str) -> None:
        if (
            not _mailbox(to)
            or not isinstance(subject, str)
            or not subject.isprintable()
            or not isinstance(text, str)
        ):
            raise ValueError("Invalid mail message.")
        if not _slots.acquire(blocking=False):
            raise MailNotSubmittedError("SMTP is busy.")
        try:
            future = _workers.submit(self._send, to, subject, text)
        except BaseException:
            _slots.release()
            raise
        future.add_done_callback(lambda _: _slots.release())
        try:
            # Also bound the caller's wait for DNS or a slow peer across several commands.
            async with asyncio.timeout(self.config.timeout * 6):
                await asyncio.wrap_future(future)
            return
        except (OSError, smtplib.SMTPException, UnicodeError, ValueError):
            pass
        raise MailDeliveryError("SMTP delivery could not be confirmed.")

    def _send(self, to: str, subject: str, text: str) -> None:
        cfg = self.config
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = cfg.sender, to, subject
        message.set_content(text)
        client = None
        try:
            try:
                if cfg.security == "tls":
                    client = smtplib.SMTP_SSL(
                        cfg.host,
                        cfg.port,
                        timeout=cfg.timeout,
                        context=ssl.create_default_context(),
                    )
                else:
                    client = smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout)
                if cfg.security == "starttls":
                    client.starttls(context=ssl.create_default_context())
                if cfg.username is not None:
                    client.login(cfg.username, cfg.password)
            except (OSError, smtplib.SMTPException, UnicodeError, ValueError):
                pass
            else:
                # A failure in send_message may have occurred after DATA reached the server.
                client.send_message(message, from_addr=cfg.sender, to_addrs=[to])
                # DATA was acknowledged. Close without waiting for another server reply.
                return
            raise MailNotSubmittedError("SMTP could not start message submission.")
        finally:
            if client is not None:
                with suppress(OSError, smtplib.SMTPException):
                    client.close()
