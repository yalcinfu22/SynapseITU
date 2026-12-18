"""Export of a user's personal data (#140, first phase).

The user confirms the password again, as for account deletion (FR-09). Every exporter reads in
one transaction, so the files agree with each other. When an exporter fails, the user gets an
error and no zip: never a partial export. No AI provider is called and no allowance is used.

The first phase answers at once. The background job, the notification when the file is ready
and the 24-hour private storage follow when the shared outbox (#174) and file storage exist.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.auth.passwords import verify_password
from app.data_export.archive import ExportFile, build_archive
from app.errors import ApiError, FieldError

logger = logging.getLogger(__name__)


class Exporter(Protocol):
    """One module's part: named files from its own tables, or none when it holds no data."""

    async def export(self, user: CurrentUser) -> list[ExportFile]: ...


class Credentials(Protocol):
    async def password_hash(self, user_id: UUID) -> str | None:
        """The stored hash, or None when the account does not exist any more."""
        ...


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
    ) -> None:
        self._credentials = credentials
        self._exporters = list(exporters)
        self._transaction = transaction
        self._clock = clock

    async def export(self, user: CurrentUser, password: str) -> Archive:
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

        files: list[ExportFile] = []
        try:
            async with self._transaction():
                for exporter in self._exporters:
                    files += await exporter.export(user)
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
