"""How the running application gets its session routes (WBS-1.1; Search Path).

Nothing here is on by default. The deployment gives five settings; with them and a database,
``mount_sessions`` connects the session routes, the token check of every protected route and,
for the local development origin only, the CORS policy.

Registration is mounted with the verification of WBS-1.2: the account and its first delivery
job are written in one transaction, and a loop of the application sends the due mails with
the shared mailer. Password reset additionally requires a dedicated delivery key and
uses a separate nonce-only durable queue (Design Spec, Section 2, R3).
"""

import asyncio
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.auth.api import recovery_router, registration_router, service_factory, session_router
from app.auth.browser import CookieTransport
from app.auth.deletion_confirmation import DeletionConfirmationDeliveryWorker
from app.auth.lifecycle import DEFAULT_SESSION_POLICY
from app.auth.local_cors import configure_local_cors
from app.auth.reset_delivery import ResetDeliveryWorker, enqueue_reset
from app.auth.tokens import AccessTokenConfig
from app.db import Database, session_factory
from app.mailer import Mailer, SmtpConfig, SmtpMailer
from app.verification.api import get_verification_service
from app.verification.db_store import (
    SqlAccounts,
    SqlInstitutionDomains,
    SqlOutbox,
    SqlVerificationTokens,
    enqueue_verification,
)
from app.verification.service import VerificationService

logger = logging.getLogger(__name__)
DELIVERY_INTERVAL_S = 5


@dataclass(frozen=True)
class AuthSettings:
    tokens: AccessTokenConfig
    transport: CookieTransport
    reset_delivery_key: bytes | None = field(default=None, repr=False)
    deletion_delivery_key: bytes | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        key = self.reset_delivery_key
        if key is not None and (
            not isinstance(key, bytes) or len(key) < 32 or key == self.tokens.signing_key
        ):
            raise ValueError("Configure a separate reset delivery key of at least 32 bytes.")
        deletion_key = self.deletion_delivery_key
        if deletion_key is not None and (
            not isinstance(deletion_key, bytes)
            or len(deletion_key) < 32
            or deletion_key == self.tokens.signing_key
            or deletion_key == key
        ):
            raise ValueError("Configure a separate deletion delivery key of at least 32 bytes.")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AuthSettings | None":
        """None when ``AUTH_SIGNING_KEY`` is not set: the application then has no login.
        A setting that is missing or not valid raises, so a wrong deployment does not start."""
        env = os.environ if env is None else env
        key = env.get("AUTH_SIGNING_KEY", "")
        if not key:
            return None
        local = env.get("AUTH_LOCAL_DEVELOPMENT", "false")
        if local not in ("true", "false"):
            raise ValueError("AUTH_LOCAL_DEVELOPMENT must be true or false")
        demo = env.get("AUTH_LOCAL_DEMO", "false")
        if demo not in ("true", "false"):
            raise ValueError("AUTH_LOCAL_DEMO must be true or false")
        try:
            issuer, audience = env["AUTH_ISSUER"], env["AUTH_AUDIENCE"]
            origin = env["AUTH_BROWSER_ORIGIN"]
        except KeyError as missing:
            raise ValueError(f"{missing.args[0]} is not set") from None
        return cls(
            tokens=AccessTokenConfig(key.encode(), issuer, audience),
            transport=CookieTransport(origin, local == "true", demo == "true"),
            reset_delivery_key=env.get("AUTH_RESET_DELIVERY_KEY", "").encode() or None,
            deletion_delivery_key=env.get("AUTH_DELETION_DELIVERY_KEY", "").encode() or None,
        )


def mailer_from_env(env: Mapping[str, str] | None = None) -> Mailer | None:
    """The shared SMTP mailer from ``SMTP_HOST``, ``SMTP_PORT``, ``SMTP_SECURITY`` and
    ``SMTP_SENDER``; None with no ``SMTP_HOST``. Then registration is not mounted: an account
    must not be made when its verification mail cannot be sent."""
    env = os.environ if env is None else env
    host = env.get("SMTP_HOST", "")
    if not host:
        return None
    return SmtpMailer(
        SmtpConfig(
            host=host,
            port=int(env.get("SMTP_PORT", "1025")),
            sender=env.get("SMTP_SENDER", "no-reply@synapseitu.localhost"),
            security=env.get("SMTP_SECURITY", "mailpit"),  # type: ignore[arg-type]
        )
    )


def mount_sessions(
    app: FastAPI, engine: AsyncEngine, settings: AuthSettings, mailer: Mailer | None = None
) -> None:
    """Login, refresh, logout and ``/auth/sessions/me``, with the settings of the deployment.
    With a mailer also registration and the e-mail verification."""
    sessions = session_factory(engine)
    app.state.auth_service_factory = service_factory(
        sessions, settings.tokens, DEFAULT_SESSION_POLICY
    )
    app.include_router(session_router(settings.transport))
    if mailer is not None:
        database = Database(engine)
        verification = VerificationService(
            outbox=SqlOutbox(sessions),
            accounts=SqlAccounts(database),
            tokens=SqlVerificationTokens(database),
            domains=SqlInstitutionDomains(database),
            mailer=mailer,
            link_base=settings.transport.origin,  # the page /verify of the frontend
        )
        app.state.verification_service = verification
        app.dependency_overrides[get_verification_service] = lambda: verification
        app.include_router(registration_router(sessions, enqueue_verification, settings.transport))
        app.state.background_jobs.append(lambda: deliver_verification_mails(verification))
        if settings.reset_delivery_key is not None:
            worker = ResetDeliveryWorker(
                sessions, settings.reset_delivery_key, mailer, settings.transport.origin
            )
            app.state.reset_delivery_worker = worker
            app.include_router(
                recovery_router(
                    sessions, settings.reset_delivery_key, enqueue_reset, settings.transport
                )
            )
            app.state.background_jobs.append(lambda: deliver_reset_mails(worker))
    # A no-op outside local development: HTTPS deployments are same-origin.
    configure_local_cors(app, settings.transport)


async def deliver_verification_mails(verification: VerificationService) -> None:
    """The delivery loop of the application: sends the due verification mails. A failure of
    one round is logged by its type only and the loop goes on (NFR-18, NFR-19)."""
    while True:
        try:
            await verification.deliver_due()
        except Exception as error:  # noqa: BLE001 - the loop must not stop
            logger.error("verification delivery failed: %s", type(error).__name__)
        await asyncio.sleep(DELIVERY_INTERVAL_S)


async def deliver_reset_mails(worker: ResetDeliveryWorker) -> None:
    """Bound each round; a crash leaves a leased job recoverable after its lease."""
    while True:
        try:
            for _ in range(20):
                if not await worker.deliver_one():
                    break
        except Exception as error:  # noqa: BLE001 - never log exception values or credentials
            logger.error("password reset delivery failed: %s", type(error).__name__)
        await asyncio.sleep(DELIVERY_INTERVAL_S)


async def deliver_deletion_confirmation_mails(
    worker: DeletionConfirmationDeliveryWorker,
) -> None:
    """Deliver queued nonce-only account deletion confirmations outside DB transactions."""
    while True:
        try:
            for _ in range(20):
                if not await worker.deliver_one():
                    break
        except Exception as error:  # noqa: BLE001 - never log exception values or credentials
            logger.error("account deletion confirmation delivery failed: %s", type(error).__name__)
        await asyncio.sleep(DELIVERY_INTERVAL_S)
