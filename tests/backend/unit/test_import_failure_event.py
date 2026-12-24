from datetime import UTC, datetime
from uuid import uuid4

from app.notifications.events import ImportFailureEvent, delivery_for, parse_event


def test_failure_event_uses_run_identity_and_report_reference():
    event = ImportFailureEvent(recipient_id=uuid4(), run_id=uuid4())
    parsed = parse_event("university_import.failed", event.model_dump_json())
    first = delivery_for(parsed, datetime.now(UTC))
    second = delivery_for(parsed, datetime.now(UTC))
    assert first.event_key == second.event_key == f"university-import-failed:{event.run_id}"
    assert first.category == "university_import_failures"
    assert first.notification.kind == "university_import_failed"
    assert first.notification.target.kind == "university_import_run"
    assert first.notification.target.id == event.run_id
