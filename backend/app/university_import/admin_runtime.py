"""Read-only import status adapter over the application's existing PostgreSQL pool."""

from sqlalchemy.ext.asyncio import AsyncEngine


class ImportStatusReader:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def fetch(self, query: str, *args):
        # The reporting queries use native asyncpg positional parameters. Keep them bound
        # and return mappings, never an unchecked user-supplied SQL string.
        async with self._engine.connect() as connection:
            result = await connection.exec_driver_sql(query, args)
            return result.mappings().all()

    async def fetchrow(self, query: str, *args):
        async with self._engine.connect() as connection:
            result = await connection.exec_driver_sql(query, args)
            return result.mappings().one_or_none()
