"""E-mail copies of in-app notices: a background job of the API process.

The delivery worker queues one ``notification.email`` job in the same transaction that
creates the in-app notice, unless the recipient turned e-mail off for the category. This
job sends it with the shared mailer. The mail names only the kind of notice and links to
the inbox, so it never carries another person's data; the inbox page checks access again.
SMTP is never called inside a database transaction (the verification mail's fence).
"""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.mailer import MailDeliveryError, Mailer, MailNotSubmittedError
from app.outbox import Claim, PostgresOutbox

logger = logging.getLogger(__name__)

BATCH = 20
INTERVAL_S = 5.0
# Waits after a failure before the message could have been submitted: 30 s, 2 min, 8 min.
RETRY_DELAYS = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=8))

# (Turkish, English). Both languages in one mail: the account stores no language choice.
SUBJECTS: dict[str, tuple[str, str]] = {
    "application_status": ("Başvurunuzun durumu değişti", "An application status changed"),
    "application_received": (
        "Fırsatınıza yeni bir başvuru geldi",
        "New application to your opportunity",
    ),
    "application_sent": ("Başvurunuz gönderildi", "Your application was sent"),
    "answer": ("Sorunuza yanıt verildi", "Someone answered your question"),
    "reply": ("Tartışmanıza yanıt verildi", "Someone replied to your discussion"),
    "interest_sent": ("Yeni bir ilgi isteği aldınız", "You received an interest request"),
    "interest_accepted": ("İlgi isteğiniz kabul edildi", "Your interest request was accepted"),
    "interest_declined": ("İlgi isteğiniz reddedildi", "Your interest request was declined"),
    "interest_withdrawn": ("Bir ilgi isteği geri çekildi", "An interest request was withdrawn"),
    "deadline": ("Bir son başvuru tarihi yaklaşıyor", "An opportunity deadline is approaching"),
    "post_hidden": ("Bir moderatör gönderinizi gizledi", "A moderator hid your post"),
    "user_warned": ("Bir moderatör uyarı verdi", "A moderator issued a warning"),
    "question_boost": ("Soru desteğinden kredi kazandınız", "You received a question boost payout"),
    "university_import_failed": (
        "Bir üniversite veri aktarımı başarısız oldu",
        "A university data import failed",
    ),
    "data_export_ready": ("Veri dışa aktarımınız hazır", "Your data export is ready"),
    "data_export_failed": (
        "Veri dışa aktarımınız hazırlanamadı",
        "Your data export could not be prepared",
    ),
}

_RECIPIENT = text("""
    SELECT u.email, n.kind FROM notifications n JOIN users u ON u.id = n.recipient_id
    WHERE n.id = :id AND n.recipient_id = :uid AND u.suspended_at IS NULL
""")


def compose(kind: str, origin: str) -> tuple[str, str]:
    """Subject and body of the copy of one notice."""
    fallback = ("Yeni bir bildiriminiz var", "You have a new notification")
    turkish, english = SUBJECTS.get(kind, fallback)
    link = f"{origin}/inbox"
    body = (
        f"{turkish}.\nAyrıntılar için SynapseITU bildirimlerinizi açın:\n{link}\n\n"
        f"{english}.\nOpen your SynapseITU notifications for the details:\n{link}\n\n"
        "Bu e-postaları Bildirim tercihleri sayfasından kapatabilirsiniz.\n"
        "You can turn these e-mails off on the Notification preferences page."
    )
    return f"SynapseITU: {english} / {turkish}", body


def retry_at(attempts: int, now: datetime) -> datetime | None:
    """The next try after attempt number ``attempts`` (1-based), or None when spent."""
    if not 1 <= attempts <= len(RETRY_DELAYS):
        return None
    return now + RETRY_DELAYS[attempts - 1]


class NotificationMailer:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], mailer: Mailer, origin: str
    ) -> None:
        self._sessions = sessions
        self._queue = PostgresOutbox(sessions)
        self._mailer = mailer
        self._origin = origin.rstrip("/")

    async def deliver_one(self) -> bool:
        """Send one due copy. False when there is none."""
        claim = await self._queue.claim_email()
        if claim is None:
            return False
        notice = _notice_id(claim)
        if claim.subject_id is None or notice is None:
            outcome = "recipient_unavailable" if notice is not None else "invalid_payload"
            await self._queue.finish_email(claim, outcome)
            return True
        async with self._sessions() as db:
            row = (
                await db.execute(_RECIPIENT, {"id": notice, "uid": claim.subject_id})
            ).one_or_none()
        if row is None:  # Suspended, deleted, or the notice is gone.
            await self._queue.finish_email(claim, "recipient_unavailable")
            return True
        if not await self._queue.begin_email_dispatch(claim):
            return True  # Another worker owns the claim now.
        subject, body = compose(row.kind, self._origin)
        try:
            await self._mailer.send(row.email, subject, body)
        except MailNotSubmittedError:
            # Nothing reached the server: safe to try again later.
            await self._queue.retry_email(claim, retry_at(claim.attempts + 1, datetime.now(UTC)))
            return True
        except MailDeliveryError:
            # The server may have accepted it; never risk a second copy.
            await self._queue.finish_email(claim, "delivery_uncertain")
            return True
        await self._queue.finish_email(claim, "handled")
        return True


def _notice_id(claim: Claim) -> UUID | None:
    try:
        data = json.loads(claim.payload)
        if not isinstance(data, dict) or set(data) != {"notification_id"}:
            return None
        return UUID(data["notification_id"])
    except (ValueError, TypeError):
        return None


async def deliver_notification_mails(mailer: NotificationMailer) -> None:
    """The loop of the API process. A failed round is logged by its type only."""
    while True:
        try:
            for _ in range(BATCH):
                if not await mailer.deliver_one():
                    break
        except Exception as error:  # noqa: BLE001 - the loop must not stop
            logger.error("notification e-mail delivery failed: %s", type(error).__name__)
        await asyncio.sleep(INTERVAL_S)
