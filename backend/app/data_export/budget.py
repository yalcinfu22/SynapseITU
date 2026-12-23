"""The size budget of one export, counted while the rows are read (second review of #183).

The service opens a budget around the exporters, and each exporter reads its rows through
``read_rows``. The rows stream from the database, and every row is counted as soon as it
arrives. When the export passes the limit, it stops at once with 503 ``export_too_large``:
no exporter reads or builds the rest of a large export first.

A row counts the UTF-8 bytes of its values. Its JSON and CSV files are larger than this, and
the service still checks the size of the finished files. The count only has to stop the work
early, close to the limit.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import TextClause

from app.db import AsyncSession
from app.errors import ApiError


def too_large() -> ApiError:
    return ApiError(
        503,
        "export_too_large",
        "Your data is too large for an immediate export. Contact the support team.",
    )


class _Budget:
    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self.used = 0

    def count(self, size: int) -> None:
        self.used += size
        if self.used > self.max_bytes:
            raise too_large()


_current: ContextVar[_Budget | None] = ContextVar("data_export_budget", default=None)


def count_bytes(size: int) -> None:
    """Charge a file against the same limit as the rows before reading it."""
    if size < 0:
        raise ValueError("A file size cannot be negative.")
    current = _current.get()
    if current is not None:
        current.count(size)


@contextmanager
def budget(max_bytes: int) -> Iterator[None]:
    """Every ``read_rows`` inside the block counts against one limit."""
    token = _current.set(_Budget(max_bytes))
    try:
        yield
    finally:
        _current.reset(token)


async def read_rows(
    session: AsyncSession, query: TextClause, params: dict[str, Any]
) -> list[dict[str, Any]]:
    """The rows of the query as dictionaries, counted against the export's budget."""
    current = _current.get()
    rows: list[dict[str, Any]] = []
    result = await session.stream(query, params)
    try:
        async for mapping in result.mappings():
            row = dict(mapping)
            if current is not None:
                current.count(sum(len(str(v).encode()) for v in row.values() if v is not None))
            rows.append(row)
    finally:  # also when the budget stops the export: release the server-side cursor
        await result.close()
    return rows
