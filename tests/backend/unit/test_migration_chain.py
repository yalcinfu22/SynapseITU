"""The Alembic chain of the repository (WBS-14.3, E08): one line, one head.

Each new migration follows the head of ``dev`` on its merge day. Two heads, or a revision
that points to one that is not in the repository, stop every ``alembic upgrade``.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[3] / "backend"


def test_the_migrations_are_one_chain_from_the_baseline_to_one_head():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    script = ScriptDirectory.from_config(config)

    assert len(script.get_heads()) == 1
    chain = [revision.revision for revision in script.walk_revisions()]
    versions = list((BACKEND / "migrations" / "versions").glob("*.py"))
    assert chain[-1] == "001" and len(chain) == len(versions)
    # The AI allowance and the credit ledger (WBS-11.1) follow the session tables of WBS-1.1.
    start = chain.index("009")
    assert chain[start : start + 4] == ["009", "008", "verification_jobs", "auth_sessions"]
    assert chain[:start] == [
        "account_deletion_confirmation",
        "account_erasure",
        "cv_summary_highlights",
        "data_export_jobs",
        "profile_languages",
        "institution_info",
        "opportunity_details",
        "notification_email",
        "chat_conversations",
        "import_failure_notices",
        "allowance_reservation_lease",
        "ai_usage",
        "cv_adaptations",
        "password_reset_jobs",
        "cv_summary_jobs",
        "cv_profiles",
        "admin_settings",
        "012",
        "011",
        "hidden_opportunities",
    ]
