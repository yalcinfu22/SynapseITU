"""The opportunities a student hid, in the data export (#253, #139; migration hidden_opportunities).

A mark is personal data of the student, so only the student's own marks are read. A mark stays
when the opportunity closes, and the export then still names it. A mark goes away with its
opportunity, so a deleted opportunity is not in the export.
"""

from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, list_files
from app.data_export.budget import read_rows
from app.db import Database

_HIDDEN = text("""
    SELECT o.title AS opportunity, i.name AS institution, h.created_at AS hidden_at
    FROM hidden_opportunities AS h
    JOIN opportunities AS o ON o.id = h.opportunity_id
    JOIN institutions AS i ON i.id = o.institution_id
    WHERE h.student_id = :id
    ORDER BY h.created_at, h.opportunity_id
""")


class HiddenOpportunitiesExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        rows = await read_rows(self._database.session(), _HIDDEN, {"id": user.id})
        return list_files(
            "hidden_opportunities",
            rows,
            Description(
                "Aramada gizlediğiniz fırsatlar ve gizleme zamanı.",
                "The opportunities you hid in the search, and when.",
            ),
        )
