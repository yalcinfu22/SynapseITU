"""The student's original PDF and current CV summary in the account export (#253)."""

import asyncio
from collections.abc import Callable

from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, json_file
from app.data_export.budget import count_bytes, read_rows
from app.db import Database
from app.errors import ApiError
from app.profiles.cv_storage import LocalPrivateCvStorage

_CURRENT = text("""
    SELECT d.storage_key, d.size_bytes, s.summary
    FROM cv_documents AS d
    LEFT JOIN cv_summaries AS s ON s.cv_document_id = d.id
        AND s.status = 'ready' AND d.consent_version = :consent_version
    WHERE d.user_id = :user_id
""")


class CvExporter:
    def __init__(
        self,
        database: Database,
        storage: Callable[[], LocalPrivateCvStorage | None],
        *,
        consent_version: str | None,
    ) -> None:
        self._database = database
        self._storage = storage
        self._consent_version = consent_version

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        # The account export is open to every role. Private CV access is narrower.
        if user.role != "student" or not user.verified:
            return []

        rows = await read_rows(
            self._database.session(),
            _CURRENT,
            {"user_id": user.id, "consent_version": self._consent_version},
        )
        if not rows:
            return []

        [row] = rows
        size = row["size_bytes"]
        count_bytes(size)
        storage = self._storage()
        try:
            if storage is None:
                raise OSError("Private storage is unavailable.")
            content = await asyncio.to_thread(storage.read, row["storage_key"], expected_size=size)
        except OSError:
            # A concurrent replacement can retire the file after the snapshot began.
            # Never return a partial archive or expose the private storage path.
            raise ApiError(
                503, "export_unavailable", "Your data could not be exported. Try again later."
            ) from None

        files = [
            ExportFile(
                "cv.pdf",
                content,
                Description(
                    "Yüklediğiniz orijinal CV. Arşiv yalnızca güncel onay kapsamında hazır "
                    "olan özeti içerir. Sistem önceki onay kapsamında oluşturulan bir özeti "
                    "saklıyor olsa bile bu arşive eklemez.",
                    "Your original uploaded CV. The archive includes a summary only when it "
                    "is ready under the current consent terms. A summary from older consent "
                    "terms may still be stored but is excluded from this archive.",
                ),
            )
        ]
        if row["summary"] is not None:
            files.append(
                json_file(
                    "cv_summary.json",
                    row["summary"],
                    Description(
                        "Güncel CV özetiniz. Varsa paragrafı (highlights) ve çıkarılan ilgi "
                        "alanlarını (inferred_interests) yapay zekâ üretti.",
                        "Your current CV summary. Its paragraph (highlights) and inferred "
                        "interests (inferred_interests), if any, are AI-generated.",
                    ),
                )
            )
        return files
