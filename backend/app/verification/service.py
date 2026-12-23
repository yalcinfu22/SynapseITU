"""E-mail verification (WBS-1.2; US-04, US-05, SC-FR-04; FR-02, FR-04, NFR-18).

    registration (#103) → outbox job → deliver_due(): new link (only its digest is stored,
    valid 24 h) → mail; a confirmed pre-submission failure is retried at most 3 times, then an Admin approves
    the account manually → POST /auth/verify: one transaction checks the token and the
    domain and marks the account verified (``VerificationTokens.verify``)

``deliver_due`` is the work of the background worker; the worker process itself is open
point O1. The raw link is only in the mail, never in the store or a log.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from app.auth.current_user import CurrentUser
from app.auth.tokens import (
    digest_opaque_token,
    generate_opaque_token,
    opaque_token_expires_at,
)
from app.mailer import MailDeliveryError, Mailer, MailNotSubmittedError
from app.verification.ports import (
    Accounts,
    DeliveryJob,
    InstitutionDomains,
    Outbox,
    TokenCheck,
    VerificationTokens,
)

MAX_RETRIES = 3  # NFR-18: the first try and at most 3 retries
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))
RESEND_INTERVAL = timedelta(minutes=1)
BATCH = 20

SUBJECT = "SynapseITU: e-posta adresinizi doğrulayın / verify your e-mail"
BODY = """Merhaba,

SynapseITU hesabınızı doğrulamak için bu bağlantıyı açın:
{link}

Bağlantı 24 saat geçerlidir. Hesabı siz açmadıysanız bu e-postayı yok sayabilirsiniz.

---

Hello,

Open this link to verify your SynapseITU account:
{link}

The link is valid for 24 hours. If you did not create the account, you can ignore this e-mail.
"""


class Resend(StrEnum):
    QUEUED = "queued"
    ALREADY_VERIFIED = "already_verified"
    TOO_SOON = "too_soon"


def domain_allowed(email: str, allowed: frozenset[str]) -> bool:
    """The domain of the address, or a domain above it, is on the list: "itu.edu.tr" allows
    "student.itu.edu.tr", but not "notitu.edu.tr" or "itu.edu.tr.evil.com"."""
    domain = email.rpartition("@")[2].lower()
    return any(domain == d or domain.endswith("." + d) for d in allowed)


def _now() -> datetime:
    return datetime.now(UTC)


class VerificationService:
    def __init__(
        self,
        *,
        outbox: Outbox,
        accounts: Accounts,
        tokens: VerificationTokens,
        domains: InstitutionDomains,
        mailer: Mailer,
        link_base: str,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.outbox = outbox
        self.accounts = accounts
        self.tokens = tokens
        self.domains = domains
        self.mailer = mailer
        self.link_base = link_base.rstrip("/")
        self.clock = clock

    async def deliver_due(self) -> int:
        """Send the due verification mails; the number of mails sent."""
        sent = 0
        for job in await self.outbox.due(self.clock(), BATCH):
            sent += await self._deliver(job)
        return sent

    async def _deliver(self, job: DeliveryJob) -> int:
        email = await self.accounts.pending_email(job.user_id)
        if email is None:  # verified, suspended or deleted in the meantime
            await self.outbox.done(job.id)
            return 0
        now = self.clock()
        token = generate_opaque_token()
        expires_at = opaque_token_expires_at("verify", issued_at=now)
        # Stored before the mail goes out, so a link that arrives always works.
        if not await self.tokens.save(job.user_id, digest_opaque_token(token), now, expires_at):
            await self.outbox.done(job.id)
            return 0
        link = f"{self.link_base}/verify?token={token}"
        # A lease may have elapsed while earlier jobs in the batch were processed.
        # Never submit SMTP until the current claim has durably recorded admission.
        if not await self.outbox.begin_dispatch(job.id):
            return 0
        try:
            await self.mailer.send(email, SUBJECT, BODY.format(link=link))
        except MailNotSubmittedError:
            attempts = job.attempts + 1
            retry_at = now + RETRY_DELAYS[attempts - 1] if attempts <= MAX_RETRIES else None
            await self.outbox.failed(job.id, attempts, retry_at)
            return 0
        except MailDeliveryError:
            # DATA might already have reached the recipient. Preserve the token,
            # record uncertainty, and let the user explicitly request another link.
            await self.outbox.uncertain(job.id)
            return 0
        await self.outbox.done(job.id)
        return 1

    async def verify(self, token: str) -> TokenCheck:
        try:
            digest = digest_opaque_token(token)
        except ValueError:
            return TokenCheck.INVALID
        allowed = await self.domains.allowed()
        return await self.tokens.verify(
            digest, self.clock(), lambda email: domain_allowed(email, allowed)
        )

    async def resend(self, user: CurrentUser) -> Resend:
        """A new link for the logged-in user, at most once a minute (FR-02)."""
        if user.verified:
            return Resend.ALREADY_VERIFIED
        last = await self.tokens.last_issued(user.id)
        if last is not None and self.clock() - last < RESEND_INTERVAL:
            return Resend.TOO_SOON
        await self.outbox.add(user.id)
        return Resend.QUEUED
