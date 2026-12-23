"""The deadline is an instant, and the search uses that instant (WBS-7.1; FR-30, FR-36, FR-37).

The opportunity module (WBS-5.1) accepts an application only while ``now < deadline``. The
eligibility rules compared calendar days in UTC, so after the instant of the deadline the
search and the eligible pool gave "eligible" until that UTC day ended, and the application
was refused. With a clock that gives the instant, the two modules agree.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.chatbot_tools.tools import ChatbotTools
from app.eligibility.db_store import eligibility_opportunity
from app.eligibility.models import Opportunity, Profile
from app.eligibility.rules import accepts_applications, evaluate
from app.eligibility.service import EligibilityService, InMemoryStore
from app.main import create_app
from app.opportunities import models as stored

DEADLINE = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)  # 12:00 in Istanbul
DAY = DEADLINE.date()
STUDENT = "student-1"


def opportunity(title: str = "React assistant", closes_at: datetime | None = DEADLINE):
    day = closes_at.date() if closes_at else DAY
    return Opportunity(id=title, title=title, description="d", deadline=day, closes_at=closes_at)


def record(deadline: datetime = DEADLINE) -> stored.Opportunity:
    return stored.Opportunity(
        id=uuid4(),
        owner_id=uuid4(),
        institution_id=uuid4(),
        title="React assistant",
        description="d",
        deadline=deadline,
        status="open",
        created_at=deadline - timedelta(days=30),
        updated_at=deadline - timedelta(days=30),
        published_at=deadline - timedelta(days=30),
        requirements=[],
    )


class NoRecords:
    async def active(self, kind=None):
        return []

    async def get(self, record_id):
        return None

    async def links(self, record_id):
        return []


# --- The rule --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "accepted"),
    [
        (DEADLINE - timedelta(seconds=1), True),
        (DEADLINE, False),  # the opportunity module: only while now < deadline
        (DEADLINE + timedelta(hours=3), False),  # the same UTC day, after the instant
        (DEADLINE + timedelta(days=1), False),
    ],
)
def test_with_the_instant_the_deadline_ends_at_its_time_not_at_the_end_of_its_day(now, accepted):
    assert accepts_applications(opportunity(), now.date(), now) is accepted


def test_the_verdict_has_the_blocker_from_the_instant_of_the_deadline():
    now = DEADLINE + timedelta(hours=3)

    evaluation = evaluate(opportunity(), Profile(student_id=STUDENT), now.date(), now)

    assert evaluation.blockers == ["deadline_passed"]
    assert evaluation.verdict == "not_eligible"


def test_a_caller_with_no_instant_keeps_the_day_rule():
    # The application service gives only the day; it checks the instant itself before.
    assert accepts_applications(opportunity(), DAY) is True
    assert accepts_applications(opportunity(), DAY + timedelta(days=1)) is False


def test_an_opportunity_with_only_a_day_keeps_the_day_rule_with_a_clock():
    only_day = opportunity(closes_at=None)

    assert accepts_applications(only_day, DAY, DEADLINE + timedelta(hours=3)) is True


@pytest.mark.parametrize("minutes", [-1440, -1, 0, 1, 180, 1440])
def test_the_search_rule_and_the_opportunity_module_agree_at_each_instant(minutes):
    stored_record = record()
    now = DEADLINE + timedelta(minutes=minutes)

    ours = accepts_applications(eligibility_opportunity(stored_record, {}), now.date(), now)

    assert ours is stored_record.accepts_applications(now)


# --- The store, the service and the application ----------------------------------------------


def test_the_store_gives_the_instant_and_keeps_the_day():
    result = eligibility_opportunity(record(), {})

    assert result.closes_at == DEADLINE
    assert result.deadline == DAY


def service(now: datetime) -> EligibilityService:
    later = opportunity("Later today", DEADLINE + timedelta(hours=10))
    store = InMemoryStore([opportunity(), later], [Profile(student_id=STUDENT)])
    return EligibilityService(store, now=lambda: now)


async def test_the_search_says_deadline_passed_after_the_instant_on_the_same_day():
    result = await service(DEADLINE + timedelta(hours=3)).search(STUDENT)

    found = {e.opportunity.title: (e.verdict, e.blockers) for e in result.items}
    assert found == {
        "React assistant": ("not_eligible", ["deadline_passed"]),
        "Later today": ("eligible", []),
    }


async def test_the_eligible_pool_of_most_fitting_leaves_it_out_after_the_instant():
    pool = await service(DEADLINE + timedelta(hours=3)).eligible_pool(STUDENT)

    assert [e.opportunity.title for e in pool] == ["Later today"]


async def test_a_service_with_only_a_day_clock_keeps_the_day_rule():
    store = InMemoryStore([opportunity()], [Profile(student_id=STUDENT)])
    by_day = EligibilityService(store, today=lambda: DAY)

    assert [e.verdict for e in (await by_day.search(STUDENT)).items] == ["eligible"]


def test_the_running_application_gives_the_instant_to_the_search(monkeypatch):
    at = datetime(2030, 1, 1, 22, 0, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz)

    monkeypatch.setattr("app.main.datetime", Clock, raising=False)
    app = create_app(database_url="postgresql://user:password@127.0.0.1:1/none")

    assert app.state.eligibility_service._now() == at
    assert app.state.eligibility_service._today() == date(2030, 1, 1)


# --- The chatbot tools use the same rule -----------------------------------------------------


async def test_the_chatbot_tools_leave_it_out_after_the_instant():
    now = DEADLINE + timedelta(hours=3)
    later = opportunity("Later today", DEADLINE + timedelta(hours=10))
    store = InMemoryStore([opportunity(), later], [])
    tools = ChatbotTools(store, NoRecords(), now=lambda: now)

    listed = await tools.call("search_opportunities", {})
    one = await tools.call("get_opportunity", {"id": "React assistant"})

    assert [r["title"] for r in listed["results"]] == ["Later today"]
    assert one["found"] is False


async def test_chatbot_tools_with_only_a_day_clock_keep_the_day_rule():
    store = InMemoryStore([opportunity()], [])
    tools = ChatbotTools(store, NoRecords(), today=lambda: DAY)

    listed = await tools.call("search_opportunities", {})

    assert [r["title"] for r in listed["results"]] == ["React assistant"]
