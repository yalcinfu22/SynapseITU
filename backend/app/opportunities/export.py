"""The opportunities an owner created, in the data export (#140; migrations 001, 002 and
opportunity_details)."""

from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, list_files
from app.data_export.budget import read_rows
from app.db import Database

_OPPORTUNITIES = text("""
    SELECT o.id, o.title, o.description, i.name AS institution, o.status, o.deadline,
           o.work_time, o.location_type, o.city, o.project_status, o.tags, o.contact,
           o.created_at, o.published_at AS first_published_at, o.updated_at AS last_changed_at
    FROM opportunities AS o JOIN institutions AS i ON i.id = o.institution_id
    WHERE o.owner_id = :id
    ORDER BY o.created_at, o.id
""")

_REQUIREMENTS = text("""
    SELECT r.opportunity_id, r.rule_type, r.threshold, r.must_have, r.weight
    FROM opportunity_requirements AS r JOIN opportunities AS o ON o.id = r.opportunity_id
    WHERE o.owner_id = :id
    ORDER BY r.opportunity_id, r.position
""")


class OpportunitiesExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        session = self._database.session()
        params = {"id": user.id}
        rows = await read_rows(session, _OPPORTUNITIES, params)
        requirements: dict[object, list[dict]] = {}
        for item in await read_rows(session, _REQUIREMENTS, params):
            requirements.setdefault(item.pop("opportunity_id"), []).append(item)
        for row in rows:
            row["requirements"] = requirements.get(row.pop("id"), [])
        return list_files(
            "opportunities",
            rows,
            Description(
                "Oluşturduğunuz fırsatlar ve gereksinimleri.",
                "The opportunities you created and their requirements.",
            ),
        )
