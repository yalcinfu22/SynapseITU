from io import StringIO
from unittest.mock import Mock, patch

from alembic.migration import MigrationContext
from alembic.operations import Operations

from migrations.sql import execute_script

SQL = "-- One comment; many statements.\nSELECT 'a;b';\nSELECT 2;\n"


def test_online_script_runs_intact_in_the_driver_transaction(tmp_path):
    path = tmp_path / "migration.sql"
    path.write_text(SQL, encoding="utf-8")
    driver = Mock()
    events = Mock()

    with patch("migrations.sql.op") as op:
        op.get_context.return_value.as_sql = False
        connection = op.get_bind.return_value
        events.attach_mock(connection.exec_driver_sql, "execute")
        events.attach_mock(driver.execute, "driver_execute")
        connection.connection.dbapi_connection.run_async.side_effect = lambda fn: fn(driver)
        execute_script(path)

    assert [call.args for call in events.mock_calls] == [("SELECT 1",), (SQL,)]


def test_offline_script_keeps_comments_and_strings(tmp_path):
    path = tmp_path / "migration.sql"
    path.write_text(SQL, encoding="utf-8")

    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        execute_script(path)

    assert output.getvalue().strip() == SQL.strip()
