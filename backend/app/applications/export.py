"""The applications and interest requests of a user in the data export (#140; migrations 005, 006).

Only the user's own side: a student's applications with their status history, and the interest
requests the user sent or received. The other person is named only by their role, as on the
pages; an owner's export does not contain the applications of students.
"""

from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, list_files
from app.db import Database

_APPLICATIONS = text("""
    SELECT a.id, o.title AS opportunity, i.name AS institution, a.status,
           a.created_at AS applied_at, a.updated_at AS last_changed_at
    FROM applications AS a
    JOIN opportunities AS o ON o.id = a.opportunity_id
    JOIN institutions AS i ON i.id = o.institution_id
    WHERE a.student_id = :id
    ORDER BY a.created_at, a.id
""")

_HISTORY = text("""
    SELECT e.application_id, e.previous_status, e.new_status, e.occurred_at,
           CASE WHEN e.actor_id = :id THEN 'you'
                WHEN e.actor_id IS NULL THEN 'unknown'
                ELSE 'opportunity owner' END AS changed_by
    FROM application_events AS e
    JOIN applications AS a ON a.id = e.application_id
    WHERE a.student_id = :id
    ORDER BY e.seq
""")

_INTEREST = text("""
    SELECT o.title AS opportunity,
           CASE WHEN r.student_id = :id THEN 'student' ELSE 'opportunity owner' END AS your_side,
           CASE WHEN (r.initiator = 'student') = (r.student_id = :id) THEN 'you'
                ELSE 'the other person' END AS sent_by,
           r.message, r.status, r.created_at AS sent_at, r.decided_at
    FROM interest_requests AS r
    JOIN opportunities AS o ON o.id = r.opportunity_id
    WHERE r.student_id = :id OR r.owner_id = :id
    ORDER BY r.created_at, r.id
""")


class ApplicationsExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        session = self._database.session()
        params = {"id": user.id}
        applications = [dict(r) for r in (await session.execute(_APPLICATIONS, params)).mappings()]
        history = [dict(r) for r in (await session.execute(_HISTORY, params)).mappings()]
        interest = [dict(r) for r in (await session.execute(_INTEREST, params)).mappings()]

        titles = {a["id"]: a["opportunity"] for a in applications}
        steps: dict[object, list[dict]] = {}
        for event in history:
            steps.setdefault(event.pop("application_id"), []).append(event)
        history_rows = [
            {"opportunity": titles[a_id], **event}
            for a_id, events in steps.items()
            for event in events
        ]
        for a in applications:
            a["history"] = steps.get(a.pop("id"), [])

        return [
            *list_files(
                "applications",
                applications,
                Description(
                    "Başvurularınız ve her başvurunun durum geçmişi.",
                    "Your applications and the status history of each one.",
                ),
            ),
            *list_files(
                "application_history",
                history_rows,
                Description(
                    "Başvurularınızın durum değişiklikleri, tablo olarak.",
                    "The status changes of your applications, as a table.",
                ),
            )[1:],  # the JSON is already in applications.json
            *list_files(
                "interest_requests",
                interest,
                Description(
                    "Gönderdiğiniz ve aldığınız ilgi istekleri.",
                    "The interest requests you sent and received.",
                ),
            ),
        ]
