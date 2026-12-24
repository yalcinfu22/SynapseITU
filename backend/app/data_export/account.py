"""The account and the student profile in the data export (#140; tables of migration 001).

They stay here until the Auth (WBS-1.1) and Profile (WBS-3.1) modules give their own exporters.
The password hash is read only to check the password again; it never goes into the zip.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import TextClause, text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, json_file
from app.data_export.budget import read_rows
from app.db import Database

_ACCOUNT = text("""
    SELECT u.name, u.email, u.role, i.name AS institution, u.verified_at AS email_verified_at
    FROM users AS u LEFT JOIN institutions AS i ON i.id = u.institution_id
    WHERE u.id = :id
""")

_PROFILE = text("""
    SELECT education, skills, languages, projects, interests, preferences,
        updated_at AS last_changed_at
    FROM student_profiles WHERE user_id = :id
""")


async def _one(database: Database, query: TextClause, user_id: UUID) -> dict[str, Any] | None:
    rows = await read_rows(database.session(), query, {"id": user_id})
    return rows[0] if rows else None


class SqlCredentials:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def password_hash(self, user_id: UUID) -> str | None:
        async with self._database.transaction():
            return await self._database.session().scalar(
                text("SELECT password_hash FROM users WHERE id = :id"), {"id": user_id}
            )


class AccountExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        account = await _one(self._database, _ACCOUNT, user.id)
        if account is None:
            return []
        description = Description(
            "Hesabınız: ad, e-posta, rol, kurum ve e-posta doğrulama zamanı.",
            "Your account: name, e-mail, role, institution and e-mail verification time.",
        )
        return [json_file("account.json", account, description)]


class ProfileExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        profile = await _one(self._database, _PROFILE, user.id)
        if profile is None:
            return []
        description = Description(
            "Öğrenci profiliniz: eğitim, beceriler, projeler, ilgi alanları ve tercihler.",
            "Your student profile: education, skills, languages, projects, interests and preferences.",
        )
        return [json_file("profile.json", profile, description)]
