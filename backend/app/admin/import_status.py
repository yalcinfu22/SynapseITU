"""Mount Amr's read-only FR-69 router without owning its queries or data."""

import logging
from collections.abc import AsyncIterator
from importlib import import_module

from fastapi import APIRouter
from sqlalchemy.engine import Result
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import AsyncSession
from app.errors import ApiError

logger = logging.getLogger(__name__)


class ImportStatusConnection:
    """Bridge the router's asyncpg-style parameters onto the shared SQLAlchemy session."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _query(self, sql: str, args: tuple) -> Result:
        connection = await self.db.connection()
        return await connection.exec_driver_sql(sql, args)

    async def fetch(self, sql: str, *args):
        return (await self._query(sql, args)).mappings().all()

    async def fetchrow(self, sql: str, *args):
        return (await self._query(sql, args)).mappings().one_or_none()


def review_import_router(sessions: async_sessionmaker[AsyncSession]) -> APIRouter:
    try:
        importer = import_module("app.university_import.admin_api")
    except ModuleNotFoundError as error:
        if error.name not in {"app.university_import", "app.university_import.admin_api"}:
            raise
        raise RuntimeError("Import status requires the reviewed PR #63 router.") from None

    async def connection() -> AsyncIterator[ImportStatusConnection]:
        try:
            async with sessions() as db, db.begin():
                sql = await db.connection()
                await sql.exec_driver_sql("SET TRANSACTION READ ONLY")
                await sql.exec_driver_sql("SET LOCAL statement_timeout = '2500ms'")
                yield ImportStatusConnection(db)
            return
        except (OSError, SQLAlchemyError):
            logger.warning("University import status database unavailable")
        raise ApiError(
            503, "import_status_unavailable", "Import status is temporarily unavailable."
        )

    return importer.create_admin_import_router(connection)
