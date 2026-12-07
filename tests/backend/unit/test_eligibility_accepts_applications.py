"""One rule for "accepts applications", for the 7.1 blockers and the chatbot tools (D-10.3-06)."""

from datetime import date

from app.eligibility.models import Opportunity, Profile
from app.eligibility.rules import accepts_applications, evaluate

TODAY = date(2026, 11, 28)
CASES = [
    ("open", None, True),
    ("open", date(2026, 12, 31), True),
    ("open", TODAY, True),  # the deadline day itself still counts
    ("open", date(2026, 11, 27), False),
    ("closed", None, False),
    ("closed", date(2026, 12, 31), False),
    ("draft", None, False),
    ("archived", None, False),
]


def opportunity(status: str, deadline: date | None) -> Opportunity:
    return Opportunity(id="o", title="t", description="d", status=status, deadline=deadline)


def test_open_status_and_a_deadline_that_has_not_passed():
    for status, deadline, expected in CASES:
        result = accepts_applications(opportunity(status, deadline), TODAY)
        assert result is expected, (status, deadline)


def test_the_blockers_of_the_verdict_follow_the_same_rule():
    for status, deadline, expected in CASES:
        evaluation = evaluate(opportunity(status, deadline), Profile(student_id="s"), TODAY)
        assert (evaluation.blockers == []) is expected, (status, deadline)
