"""Internal CV erasure obligations for the coordinated account-deletion flow.

A snapshot describes tracked database obligations, not provider-side erasure.
Read after committed account deletion, using the authoritative database.
Never expose this internal query as an unauthenticated or student-facing API.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.profiles.cv_repository import MAX_CLEANUP_ATTEMPTS

_OBLIGATIONS = text("""
    SELECT
        EXISTS (SELECT 1 FROM users WHERE id = :owner) AS account_present,
        (SELECT count(*) FROM cv_documents WHERE user_id = :owner)
            AS current_documents,
        (SELECT count(*) FROM cv_file_intents WHERE owner_id = :owner)
            AS outstanding_files,
        (SELECT count(*) FROM cv_file_intents
            WHERE owner_id = :owner AND failed_attempts >= :max_attempts)
            AS exhausted_files,
        (SELECT count(*) FROM cv_summary_dispatch_intents WHERE owner_id = :owner)
            AS unresolved_dispatches
""")


@dataclass(frozen=True, slots=True)
class CvErasureObligations:
    account_present: bool
    current_documents: int
    outstanding_files: int
    exhausted_files: int
    unresolved_dispatches: int

    @property
    def tracked_obligations_clear(self) -> bool:
        """Not a certificate of complete personal-data erasure."""
        return (
            not self.account_present
            and self.current_documents == 0
            and self.outstanding_files == 0
            and self.exhausted_files == 0
            and self.unresolved_dispatches == 0
        )


async def read_cv_erasure_obligations(
    session: AsyncSession, owner_id: UUID
) -> CvErasureObligations:
    """Read one consistent statement snapshot in a caller-owned transaction.

    The caller must authenticate the erasure workflow and retain the original
    account identity without reuse. Use a fresh transaction after deletion
    commits. Missing schema or query errors must propagate, not return zero.
    The result excludes provider retention, backups and process-local memory.
    """
    if not session.in_transaction():
        raise RuntimeError("Erasure obligation inspection requires a caller transaction.")
    if not isinstance(owner_id, UUID):
        raise TypeError("Erasure owner identity must be a UUID.")
    row = (
        (
            await session.execute(
                _OBLIGATIONS, {"owner": owner_id, "max_attempts": MAX_CLEANUP_ATTEMPTS}
            )
        )
        .mappings()
        .one()
    )
    return CvErasureObligations(**dict(row))
