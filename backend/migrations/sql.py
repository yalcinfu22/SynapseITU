"""Execute a reviewed PostgreSQL script in the current Alembic transaction."""

from pathlib import Path

from alembic import op


def execute_script(path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    context = op.get_context()
    if context.as_sql:
        context.impl.static_output(sql.rstrip())
        return

    connection = op.get_bind()
    # Start asyncpg's lazy driver transaction before bypassing statement preparation.
    connection.exec_driver_sql("SELECT 1")
    connection.connection.dbapi_connection.run_async(lambda driver: driver.execute(sql))
