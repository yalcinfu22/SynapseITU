"""WBS-1.2: e-mail verification (US-04, US-05, SC-FR-04; FR-02, FR-03, FR-04, NFR-18).

The registration (WBS-1.1, #103) writes a delivery intent to the outbox. The service sends the
link, retries a failed mail at most 3 times and then leaves the account to an Admin. The ports
are fakes that follow the contracts in ``app.verification.ports``.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.auth.current_user import CurrentUser
from app.mailer import MailDeliveryError, MailNotSubmittedError
from app.verification.ports import DeliveryJob, TokenCheck
from app.verification.service import (
    MAX_RETRIES,
    RESEND_INTERVAL,
    Resend,
    VerificationService,
)

START = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
ELIF = uuid4()
LINK_BASE = "http://localhost:3000"


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@dataclass
class Job:
    user_id: UUID
    attempts: int = 0
    retry_at: datetime | None = None
    done: bool = False
    manual: bool = False
    uncertain: bool = False


@dataclass
class FakeOutbox:
    jobs: dict[str, Job] = field(default_factory=dict)

    def put(self, user_id: UUID) -> str:
        job_id = f"job-{len(self.jobs) + 1}"
        self.jobs[job_id] = Job(user_id)
        return job_id

    async def due(self, now: datetime, limit: int) -> list[DeliveryJob]:
        ready = [
            DeliveryJob(job_id, job.user_id, job.attempts)
            for job_id, job in self.jobs.items()
            if not job.done
            and not job.manual
            and not job.uncertain
            and (job.retry_at is None or job.retry_at <= now)
        ]
        return ready[:limit]

    async def begin_dispatch(self, job_id: str) -> bool:
        return True

    async def uncertain(self, job_id: str) -> None:
        self.jobs[job_id].uncertain = True

    async def done(self, job_id: str) -> None:
        self.jobs[job_id].done = True

    async def failed(self, job_id: str, attempts: int, retry_at: datetime | None) -> None:
        job = self.jobs[job_id]
        job.attempts = attempts
        job.retry_at = retry_at
        job.manual = retry_at is None

    async def add(self, user_id: UUID) -> None:
        self.put(user_id)


@dataclass
class FakeAccounts:
    emails: dict[UUID, str] = field(default_factory=lambda: {ELIF: "elif.k@itu.edu.tr"})
    verified: set[UUID] = field(default_factory=set)

    async def pending_email(self, user_id: UUID) -> str | None:
        if user_id in self.verified:
            return None
        return self.emails.get(user_id)


@dataclass
class Row:
    user_id: UUID
    issued_at: datetime
    expires_at: datetime
    consumed: bool = False


@dataclass
class FakeTokens:
    """The contract of ``VerificationTokens.verify``: one transaction in the real adapter."""

    accounts: FakeAccounts
    rows: dict[str, Row] = field(default_factory=dict)

    async def save(
        self, user_id: UUID, digest: str, issued_at: datetime, expires_at: datetime
    ) -> bool:
        if await self.accounts.pending_email(user_id) is None:
            return False
        self.rows[digest] = Row(user_id, issued_at, expires_at)
        return True

    async def last_issued(self, user_id: UUID) -> datetime | None:
        times = [r.issued_at for r in self.rows.values() if r.user_id == user_id]
        return max(times, default=None)

    async def verify(self, digest: str, now: datetime, domain_allowed) -> TokenCheck:
        row = self.rows.get(digest)
        if row is None:
            return TokenCheck.INVALID
        if row.user_id in self.accounts.verified:
            return TokenCheck.ALREADY_VERIFIED
        if row.consumed:
            return TokenCheck.INVALID
        if now >= row.expires_at:
            return TokenCheck.EXPIRED
        if not domain_allowed(self.accounts.emails[row.user_id]):
            return TokenCheck.DOMAIN_NOT_ALLOWED
        self.accounts.verified.add(row.user_id)
        for other in self.rows.values():
            if other.user_id == row.user_id:
                other.consumed = True
        return TokenCheck.VERIFIED


class FakeDomains:
    async def allowed(self) -> frozenset[str]:
        return frozenset({"itu.edu.tr"})


@dataclass
class FakeMailer:
    failures: int = 0  # the next sends that fail
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    tried: int = 0
    unknown: bool = False

    async def send(self, to: str, subject: str, text: str) -> None:
        self.tried += 1
        if self.unknown:
            self.unknown = False
            raise MailDeliveryError("SMTP delivery could not be confirmed.")
        if self.failures:
            self.failures -= 1
            raise MailNotSubmittedError("SMTP did not start submission.")
        self.sent.append((to, subject, text))


@dataclass
class World:
    service: VerificationService
    outbox: FakeOutbox
    accounts: FakeAccounts
    tokens: FakeTokens
    mailer: FakeMailer
    clock: Clock


def world(*, failures: int = 0, email: str = "elif.k@itu.edu.tr") -> World:
    outbox = FakeOutbox()
    outbox.put(ELIF)  # written by the registration (#103)
    accounts = FakeAccounts({ELIF: email})
    tokens = FakeTokens(accounts)
    mailer = FakeMailer(failures)
    clock = Clock()
    service = VerificationService(
        outbox=outbox,
        accounts=accounts,
        tokens=tokens,
        domains=FakeDomains(),
        mailer=mailer,
        link_base=LINK_BASE,
        clock=clock,
    )
    return World(service, outbox, accounts, tokens, mailer, clock)


def link_token(text: str) -> str:
    match = re.search(rf"{re.escape(LINK_BASE)}/verify\?token=([A-Za-z0-9_-]+)", text)
    assert match, text
    return match.group(1)


async def mailed_token(w: World) -> str:
    await w.service.deliver_due()
    return link_token(w.mailer.sent[-1][2])


def student(user_id: UUID = ELIF, verified: bool = False) -> CurrentUser:
    return CurrentUser(id=user_id, role="student", verified=verified)


# ---- the link (US-04, FR-02) -----------------------------------------------------------------


async def test_a_new_account_gets_a_link_by_mail():
    w = world()
    sent = await w.service.deliver_due()
    assert sent == 1
    [(to, subject, text)] = w.mailer.sent
    assert to == "elif.k@itu.edu.tr"
    assert "SynapseITU" in subject
    assert link_token(text)
    assert "24" in text  # the link is valid for 24 hours
    assert all(job.done for job in w.outbox.jobs.values())


async def test_the_link_verifies_the_account():
    w = world()
    token = await mailed_token(w)
    assert await w.service.verify(token) is TokenCheck.VERIFIED
    assert ELIF in w.accounts.verified


async def test_only_a_digest_of_the_token_is_stored():
    w = world()
    token = await mailed_token(w)
    assert token not in w.tokens.rows
    assert all(token not in digest for digest in w.tokens.rows)


async def test_a_used_link_says_already_verified():
    w = world()
    token = await mailed_token(w)
    await w.service.verify(token)
    assert await w.service.verify(token) is TokenCheck.ALREADY_VERIFIED


async def test_an_expired_link_is_refused():
    w = world()
    token = await mailed_token(w)
    w.clock.advance(hours=24)
    assert await w.service.verify(token) is TokenCheck.EXPIRED
    assert ELIF not in w.accounts.verified


async def test_an_unknown_or_malformed_link_is_invalid():
    w = world()
    await w.service.deliver_due()
    assert await w.service.verify("A" * 43) is TokenCheck.INVALID
    assert await w.service.verify("not a token") is TokenCheck.INVALID
    assert await w.service.verify("") is TokenCheck.INVALID


async def test_a_domain_outside_the_allow_list_is_refused():
    w = world(email="elif@gmail.com")
    token = await mailed_token(w)
    assert await w.service.verify(token) is TokenCheck.DOMAIN_NOT_ALLOWED
    assert ELIF not in w.accounts.verified


async def test_a_subdomain_is_allowed_but_a_lookalike_domain_is_not():
    for email, outcome in (
        ("elif@student.itu.edu.tr", TokenCheck.VERIFIED),
        ("elif@notitu.edu.tr", TokenCheck.DOMAIN_NOT_ALLOWED),
        ("elif@itu.edu.tr.evil.com", TokenCheck.DOMAIN_NOT_ALLOWED),
    ):
        w = world(email=email)
        token = await mailed_token(w)
        assert await w.service.verify(token) is outcome, email


# ---- a failed mail (SC-FR-04, FR-04, NFR-18) ---------------------------------------------------


async def test_a_failed_mail_keeps_the_account_unverified_and_is_retried_later():
    w = world(failures=1)
    assert await w.service.deliver_due() == 0
    [job] = w.outbox.jobs.values()
    assert (job.attempts, job.done, job.manual) == (1, False, False)
    assert job.retry_at is not None and job.retry_at > START
    assert ELIF not in w.accounts.verified

    assert await w.service.deliver_due() == 0  # not before the retry time
    assert w.mailer.tried == 1
    w.clock.now = job.retry_at
    assert await w.service.deliver_due() == 1
    assert job.done


async def test_after_three_retries_an_admin_approves_the_account():
    w = world(failures=100)
    for _ in range(MAX_RETRIES + 3):
        await w.service.deliver_due()
        w.clock.advance(hours=2)
    [job] = w.outbox.jobs.values()
    assert w.mailer.tried == MAX_RETRIES + 1  # the first try and 3 retries
    assert job.manual and not job.done
    assert ELIF not in w.accounts.verified


async def test_unknown_submission_is_not_replayed_and_the_link_survives_resend():
    w = world()
    w.mailer.unknown = True
    await w.service.deliver_due()
    first = next(iter(w.tokens.rows))
    [job] = w.outbox.jobs.values()
    assert job.uncertain
    w.clock.advance(hours=1)
    assert await w.service.deliver_due() == 0
    assert w.mailer.tried == 1
    assert await w.service.resend(student()) is Resend.QUEUED
    assert await w.service.deliver_due() == 1
    assert len(w.tokens.rows) == 2
    assert not w.tokens.rows[first].consumed


async def test_no_mail_for_an_account_that_is_verified_or_gone():
    w = world()
    w.accounts.verified.add(ELIF)
    assert await w.service.deliver_due() == 0
    assert w.mailer.tried == 0
    assert all(job.done for job in w.outbox.jobs.values())


# ---- a new link (FR-02) ----------------------------------------------------------------------


async def test_an_unverified_user_can_ask_for_a_new_link():
    w = world()
    await w.service.deliver_due()
    w.clock.advance(seconds=RESEND_INTERVAL.total_seconds())
    assert await w.service.resend(student()) is Resend.QUEUED
    assert await w.service.deliver_due() == 1
    assert len(w.mailer.sent) == 2


async def test_a_new_link_is_not_sent_too_often():
    w = world()
    await w.service.deliver_due()
    assert await w.service.resend(student()) is Resend.TOO_SOON
    assert len(w.outbox.jobs) == 1


async def test_a_verified_user_needs_no_new_link():
    w = world()
    assert await w.service.resend(student(verified=True)) is Resend.ALREADY_VERIFIED
    assert len(w.outbox.jobs) == 1
