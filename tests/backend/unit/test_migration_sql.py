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


def test_the_migrations_form_one_line_with_one_head():
    """Two pull requests that each add a revision after the same parent give two heads, and
    `alembic upgrade head` fails. The PostgreSQL tests would catch it, but CI skips them, so
    this check reads the revision files only (found when #63 and #111 both followed 006)."""
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend = Path(__file__).resolve().parents[3] / "backend"
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    scripts = ScriptDirectory.from_config(config)
    assert len(scripts.get_heads()) == 1, f"several heads: {scripts.get_heads()}"
    revisions = list(scripts.walk_revisions())
    assert all(r.down_revision is None or isinstance(r.down_revision, str) for r in revisions), (
        "a merge revision: the chain must stay one line"
    )
