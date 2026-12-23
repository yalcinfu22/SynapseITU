"""Export of a user's personal data (#140, first phase).

The user confirms the password again, as for account deletion (FR-09). Every exporter reads in
one transaction, so the files agree with each other. When an exporter fails, the user gets an
error and no zip: never a partial export. No AI provider is called and no allowance is used.

The first phase answers at once, so the service bounds the work of one request (reviews of
#183): one export at a time for each user, a pause after each accepted password (also when the
export then fails), and a size budget that is counted while the rows are read
(app.data_export.budget), so a large export stops early. The exporters read from one
read-only snapshot (``Database.snapshot``), so a change in the middle of an export cannot
make its files disagree. The limits live in the memory of one backend process. The background job, the
notification when the file is ready and the 24-hour private storage follow when the shared
outbox (#174) and file storage exist; that job will replace the size limit.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.auth.passwords import verify_password
from app.data_export.archive import ExportFile, build_archive
from app.data_export.budget import budget, too_large
from app.errors import ApiError, FieldError

logger = logging.getLogger(__name__)


class Exporter(Protocol):
    """One module's part: named files from its own tables, or none when it holds no data."""

    async def export(self, user: CurrentUser) -> list[ExportFile]: ...


class Credentials(Protocol):
    async def password_hash(self, user_id: UUID) -> str | None:
        """The stored hash, or None when the account does not exist any more."""
        ...


# The files of a large account stay far below this (README, JSON and CSV of text rows). The
# answer holds the zip as base64, so the limit also bounds the memory of one request.
MAX_CONTENT_BYTES = 20 * 1024 * 1024
COOLDOWN = timedelta(minutes=1)


@dataclass(frozen=True)
class Archive:
    filename: str
    content: bytes


class DataExportService:
    def __init__(
        self,
        credentials: Credentials,
        exporters: Sequence[Exporter],
        *,
        transaction: Callable[[], AbstractAsyncContextManager[object]] = nullcontext,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_content_bytes: int = MAX_CONTENT_BYTES,
        cooldown: timedelta = COOLDOWN,
    ) -> None:
        self._credentials = credentials
        self._exporters = list(exporters)
        self._transaction = transaction
        self._clock = clock
        self._max_content_bytes = max_content_bytes
        self._cooldown = cooldown
        self._running: set[UUID] = set()
        self._last_export: dict[UUID, datetime] = {}

    async def export(self, user: CurrentUser, password: str) -> Archive:
        """429 ``export_rate_limited`` while an export of the user runs or within the pause
        after the last one. The check comes before the password: Argon2id is the costly part."""
        last = self._last_export.get(user.id)
        if user.id in self._running or (last is not None and self._clock() < last + self._cooldown):
            raise ApiError(
                429, "export_rate_limited", "You exported your data a moment ago. Try again soon."
            )
        self._running.add(user.id)
        try:
            return await self._export(user, password)
        finally:
            self._running.discard(user.id)

    async def _export(self, user: CurrentUser, password: str) -> Archive:
        stored = await self._credentials.password_hash(user.id)
        if stored is None:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        # Argon2id takes tens of milliseconds of CPU: keep it off the event loop.
        if not await asyncio.to_thread(verify_password, password, stored):
            raise ApiError(
                422,
                "invalid_password",
                "The password was not accepted.",
                [FieldError(field="password", code="invalid_password", message="Wrong password.")],
            )
        # The pause starts once the password is accepted, so a failed or too large export
        # cannot be repeated at once either (second review of #183).
        self._last_export[user.id] = self._clock()

        files: list[ExportFile] = []
        try:
            with budget(self._max_content_bytes):
                async with self._transaction():
                    for exporter in self._exporters:
                        files += await exporter.export(user)
                        if sum(len(f.content) for f in files) > self._max_content_bytes:
                            raise too_large()
        except ApiError:
            raise
        except Exception:
            # Never a partial zip. The details stay in the log, not in the answer.
            logger.exception("data export failed")
            raise ApiError(
                503, "export_unavailable", "Your data could not be exported. Try again later."
            ) from None

        names = [f.name for f in files]
        if len(names) != len(set(names)):
            raise RuntimeError("Two exporters wrote a file with the same name.")
        now = self._clock()
        return Archive(f"synapseitu-data-{now.date().isoformat()}.zip", build_archive(files, now))
