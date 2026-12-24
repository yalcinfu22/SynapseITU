"""PostgreSQL persistence for student profiles (ADR-0003).

The repository uses the existing student_profiles table.
Transaction ownership belongs to the caller.
"""

from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.profiles.models import ProfileData

_GET_PROFILE = text(
    """
    SELECT
        education,
        skills,
        languages,
        projects,
        interests,
        preferences
    FROM student_profiles
    WHERE user_id = :user_id
    """
)

_LOCK_STUDENT = text(
    """
    SELECT id
    FROM users
    WHERE id = :user_id
      AND role = 'student'
      AND verified_at IS NOT NULL
      AND suspended_at IS NULL
    FOR UPDATE
    """
)

_SAVE_PROFILE = text(
    """
    INSERT INTO student_profiles (
        user_id,
        education,
        skills,
        languages,
        projects,
        interests,
        preferences,
        updated_at
    )
    VALUES (
        :user_id,
        :education,
        :skills,
        :languages,
        :projects,
        :interests,
        :preferences,
        CURRENT_TIMESTAMP
    )
    ON CONFLICT (user_id)
    DO UPDATE SET
        education = EXCLUDED.education,
        skills = EXCLUDED.skills,
        languages = EXCLUDED.languages,
        projects = EXCLUDED.projects,
        interests = EXCLUDED.interests,
        preferences = EXCLUDED.preferences,
        updated_at = CURRENT_TIMESTAMP
    """
).bindparams(
    bindparam("education", type_=JSONB),
    bindparam("skills", type_=JSONB),
    bindparam("languages", type_=JSONB),
    bindparam("projects", type_=JSONB),
    bindparam("interests", type_=JSONB),
    bindparam("preferences", type_=JSONB),
)


class SqlProfileRepository:
    """Persist validated profiles using an existing AsyncSession."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError("Profile repository requires an active transaction.")

    async def get(
        self,
        user_id: UUID,
    ) -> ProfileData | None:
        self._require_transaction()

        result = await self._session.execute(
            _GET_PROFILE,
            {"user_id": user_id},
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        return ProfileData.model_validate(dict(row))

    async def lock_student(
        self,
        user_id: UUID,
    ) -> bool:
        self._require_transaction()

        result = await self._session.execute(
            _LOCK_STUDENT,
            {"user_id": user_id},
        )

        return result.scalar_one_or_none() is not None

    async def save(
        self,
        user_id: UUID,
        profile: ProfileData,
    ) -> None:
        self._require_transaction()

        if not await self.lock_student(user_id):
            raise PermissionError("Student account is not eligible to edit a profile.")

        validated = ProfileData.model_validate(profile.model_dump())

        payload = validated.model_dump(mode="json")

        await self._session.execute(
            _SAVE_PROFILE,
            {
                "user_id": user_id,
                **payload,
            },
        )
