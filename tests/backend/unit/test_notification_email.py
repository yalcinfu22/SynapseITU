"""The e-mail copy of an in-app notice: its text, retries and the claim outcomes."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.mailer import MailDeliveryError, MailNotSubmittedError
from app.notifications import email
from app.notifications.models import NotificationKind
from app.outbox import EMAIL_TOPIC, Claim

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
USER = UUID(int=7)
NOTICE = UUID(int=8)
KINDS = NotificationKind.__value__.__args__


def test_every_kind_has_a_subject_in_both_languages():
    assert set(email.SUBJECTS) == set(KINDS)
    for kind in KINDS:
        subject, body = email.compose(kind, "https://synapse.test")
        turkish, english = email.SUBJECTS[kind]
        assert english in subject and turkish in subject
        assert "https://synapse.test/inbox" in body
        assert turkish in body and english in body


def test_retries_wait_longer_and_then_stop():
    assert [email.retry_at(n, NOW) for n in (1, 2, 3)] == [
        NOW + timedelta(seconds=30),
        NOW + timedelta(minutes=2),
        NOW + timedelta(minutes=8),
    ]
    assert email.retry_at(4, NOW) is None


class Queue:
    def __init__(self, claim):
        self.claim = claim
        self.finished = []
        self.retried = []
        self.fence = True

    async def claim_email(self):
        claim, self.claim = self.claim, None
        return claim

    async def begin_email_dispatch(self, claim):
        return self.fence

    async def finish_email(self, claim, outcome):
        self.finished.append(outcome)

    async def retry_email(self, claim, at):
        self.retried.append(at)


class Sessions:
    def __init__(self, row):
        self.row = row

    def __call__(self):
        sessions = self

        class Session:
            async def __aenter__(self):
                result = SimpleNamespace(one_or_none=lambda: sessions.row)
                return SimpleNamespace(execute=AsyncMock(return_value=result))

            async def __aexit__(self, *exc):
                return False

        return Session()


def worker(row, claim, mailer):
    sender = email.NotificationMailer(Sessions(row), mailer, "https://synapse.test/")
    sender._queue = Queue(claim)
    return sender


def claim(payload=None, subject=USER, attempts=0):
    body = json.dumps({"notification_id": str(NOTICE)} if payload is None else payload)
    return Claim("key", UUID(int=9), EMAIL_TOPIC, body, attempts, subject)


ROW = SimpleNamespace(email="student@itu.edu.tr", kind="application_sent")


async def test_sends_the_copy_to_the_recipient_and_finishes_it():
    mailer = SimpleNamespace(send=AsyncMock())
    sender = worker(ROW, claim(), mailer)
    assert await sender.deliver_one()
    to, subject, body = mailer.send.await_args.args
    assert to == "student@itu.edu.tr" and "Your application was sent" in subject
    assert "https://synapse.test/inbox" in body
    assert sender._queue.finished == ["handled"]
    assert not await sender.deliver_one()


@pytest.mark.parametrize(
    ("row", "job", "outcome"),
    [
        (None, claim(), "recipient_unavailable"),
        (ROW, claim(subject=None), "recipient_unavailable"),
        (ROW, claim(payload={"notification_id": "x"}), "invalid_payload"),
        (ROW, claim(payload={"other": str(NOTICE)}), "invalid_payload"),
    ],
)
async def test_nothing_is_sent_for_a_gone_recipient_or_a_bad_payload(row, job, outcome):
    mailer = SimpleNamespace(send=AsyncMock())
    sender = worker(row, job, mailer)
    assert await sender.deliver_one()
    mailer.send.assert_not_awaited()
    assert sender._queue.finished == [outcome]


async def test_a_lost_fence_sends_nothing():
    mailer = SimpleNamespace(send=AsyncMock())
    sender = worker(ROW, claim(), mailer)
    sender._queue.fence = False
    assert await sender.deliver_one()
    mailer.send.assert_not_awaited()
    assert sender._queue.finished == []


async def test_a_failure_before_submission_is_retried_and_an_uncertain_one_is_not():
    early = worker(
        ROW, claim(attempts=1), SimpleNamespace(send=AsyncMock(side_effect=MailNotSubmittedError()))
    )
    assert await early.deliver_one()
    assert len(early._queue.retried) == 1 and early._queue.retried[0] is not None
    assert early._queue.finished == []

    late = worker(ROW, claim(), SimpleNamespace(send=AsyncMock(side_effect=MailDeliveryError())))
    assert await late.deliver_one()
    assert late._queue.finished == ["delivery_uncertain"] and late._queue.retried == []
