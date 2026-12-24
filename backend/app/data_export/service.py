"""Export of a user's personal data (#140; background job of #253).

The user confirms the password again, as for account deletion (FR-09), and the export starts
as a job (app.data_export.jobs): one export for each user in 24 hours, also with several
backend processes, because the job table holds the rule. A worker builds the zip
(app.data_export.worker); the user is told when it is ready and downloads it from the account
page for 24 hours. Only its user can download it.

Every exporter reads from one read-only snapshot (``Database.snapshot``), so a change in the
middle of an export cannot make its files disagree. When an exporter fails, the job fails and
is tried again: never a partial zip. No AI provider is called and no allowance is used. A
size budget, counted while the rows are read (app.data_export.budget), stops a very large
export early.
"""

import asyncio
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.auth.passwords import verify_password
from app.data_export.archive import ExportFile, build_archive
from app.data_export.budget import budget, too_large
from app.data_export.jobs import AccountGone, ExportJob, StoredFile
from app.errors import ApiError, FieldError


class Exporter(Protocol):
    """One module's part: named files from its own tables, or none when it holds no data."""

    async def export(self, user: CurrentUser) -> list[ExportFile]: ...


class Credentials(Protocol):
    async def password_hash(self, user_id: UUID) -> str | None:
        """The stored hash, or None when the account does not exist any more."""
        ...


class Jobs(Protocol):
    async def latest(self, user_id: UUID) -> ExportJob | None: ...

    async def blocking(self, user_id: UUID) -> ExportJob | None: ...

    async def start(self, user_id: UUID) -> ExportJob | None: ...

    async def download(self, user_id: UUID, job_id: UUID) -> StoredFile | None: ...


# A safety limit. The worker holds the zip, not a request, so it can be larger than in the
# first phase; the download still sends it as base64 in JSON.
MAX_CONTENT_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class Archive:
    filename: str
    content: bytes


def _rate_limited() -> ApiError:
    return ApiError(
        429,
        "export_rate_limited",
        "You exported your data in the last 24 hours. Download that export or try again later.",
    )


def _logged_out() -> ApiError:
    return ApiError(401, "not_authenticated", "Log in to continue.")


class DataExportService:
    def __init__(
        self,
        credentials: Credentials,
        exporters: Sequence[Exporter],
        *,
        jobs: Jobs | None = None,
        transaction: Callable[[], AbstractAsyncContextManager[object]] = nullcontext,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_content_bytes: int = MAX_CONTENT_BYTES,
    ) -> None:
        self._credentials = credentials
        self._exporters = list(exporters)
        self._jobs = jobs
        self._transaction = transaction
        self._clock = clock
        self._max_content_bytes = max_content_bytes

    def _job_store(self) -> Jobs:
        if self._jobs is None:
            raise ApiError(503, "not_configured", "The data export is not available yet.")
        return self._jobs

    async def start(self, user: CurrentUser, password: str) -> ExportJob:
        """429 ``export_rate_limited`` when an export of the last 24 hours exists (a failed
        one does not count). The check comes before the password: Argon2id is the costly
        part. The job store checks again under a lock, so two starts give one job."""
        jobs = self._job_store()
        if await jobs.blocking(user.id) is not None:
            raise _rate_limited()
        await self.check_password(user, password)
        try:
            job = await jobs.start(user.id)
        except AccountGone:
            raise _logged_out() from None
        if job is None:
            raise _rate_limited()
        return job

    async def latest(self, user: CurrentUser) -> ExportJob | None:
        return await self._job_store().latest(user.id)

    async def download(self, user: CurrentUser, job_id: UUID) -> Archive:
        """404 for a job of another user or none at all; 409 while it is prepared or after
        it failed; 410 ``export_expired`` 24 hours after it was ready."""
        stored = await self._job_store().download(user.id, job_id)
        if stored is None:
            raise ApiError(404, "export_not_found", "This data export does not exist.")
        if stored.state == "expired":
            raise ApiError(
                410, "export_expired", "This data export has expired. Start a new export."
            )
        if stored.state != "ready" or stored.content is None or stored.filename is None:
            raise ApiError(409, "export_not_ready", "This data export is not ready.")
        return Archive(stored.filename, stored.content)

    async def check_password(self, user: CurrentUser, password: str) -> None:
        stored = await self._credentials.password_hash(user.id)
        if stored is None:
            raise _logged_out()
        # Argon2id takes tens of milliseconds of CPU: keep it off the event loop.
        if not await asyncio.to_thread(verify_password, password, stored):
            raise ApiError(
                422,
                "invalid_password",
                "The password was not accepted.",
                [FieldError(field="password", code="invalid_password", message="Wrong password.")],
            )

    async def build(self, user: CurrentUser) -> Archive:
        """The zip of every exporter, read from one snapshot. Any failure raises, so the
        worker tries again; a too large export raises 503 ``export_too_large``."""
        files: list[ExportFile] = []
        with budget(self._max_content_bytes):
            async with self._transaction():
                for exporter in self._exporters:
                    files += await exporter.export(user)
                    if sum(len(f.content) for f in files) > self._max_content_bytes:
                        raise too_large()
        names = [f.name for f in files]
        if len(names) != len(set(names)):
            raise RuntimeError("Two exporters wrote a file with the same name.")
        now = self._clock()
        return Archive(f"synapseitu-data-{now.date().isoformat()}.zip", build_archive(files, now))
