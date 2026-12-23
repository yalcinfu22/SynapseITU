"""The responses give the instant of a deadline, so a page can show it in the student's time.

``deadline`` in ``OpportunityBrief`` is the calendar day of the instant in UTC: a deadline at
01:00 in Istanbul is the day before in UTC. ``closes_at`` is the instant, with a time zone.
``deadline`` stays as it is for a client that reads only it (WBS-7.1, WBS-8.2; FR-35, FR-38).
"""

from datetime import UTC, date, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from app.ai_search.schemas import ItemOut
from app.ai_search.service import Item
from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.db_store import eligibility_opportunity
from app.eligibility.models import Opportunity, Profile
from app.eligibility.schemas import HiddenItemOut, OpportunityBrief
from app.eligibility.service import (
    EligibilityService,
    HiddenItem,
    InMemoryHiddenOpportunities,
    InMemoryStore,
)
from app.main import create_app
from app.opportunities import models as stored

# 20 December 01:00 in Istanbul is 19 December 22:00 in UTC.
INSTANT = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)


def with_instant() -> Opportunity:
    return Opportunity(
        id="react", title="React assistant", description="d", deadline=INSTANT.date(),
        closes_at=INSTANT,
    )  # fmt: skip


def only_day() -> Opportunity:
    return Opportunity(id="day", title="Day only", description="d", deadline=date(2026, 12, 31))


def client(hidden: InMemoryHiddenOpportunities | None = None) -> TestClient:
    store = InMemoryStore([with_instant(), only_day()], [Profile(student_id=str(STUDENT.id))])
    app = create_app()
    app.state.eligibility_service = EligibilityService(store, hidden=hidden, now=lambda: NOW)
    app.dependency_overrides[authenticate] = lambda: STUDENT
    return TestClient(app)


def test_the_brief_has_the_instant_and_keeps_the_day():
    brief = OpportunityBrief.of(with_instant())

    assert brief.closes_at == INSTANT
    assert brief.deadline == date(2026, 12, 19)


def test_the_search_answer_gives_the_instant_with_a_time_zone():
    body = client().get("/eligibility/opportunities").json()

    react = next(i["opportunity"] for i in body["items"] if i["opportunity"]["id"] == "react")
    assert datetime.fromisoformat(react["closes_at"]) == INSTANT
    assert datetime.fromisoformat(react["closes_at"]).tzinfo is not None
    assert react["deadline"] == "2026-12-19"  # as before, for a client that reads only it


def test_an_opportunity_with_only_a_day_has_no_instant():
    body = client().get("/eligibility/opportunities").json()

    day = next(i["opportunity"] for i in body["items"] if i["opportunity"]["id"] == "day")
    assert day["closes_at"] is None
    assert day["deadline"] == "2026-12-31"


async def test_the_hidden_list_gives_the_instant_too():
    hidden = InMemoryHiddenOpportunities()
    await hidden.hide(str(STUDENT.id), "react")

    body = client(hidden).get("/eligibility/hidden-opportunities").json()

    [item] = body["items"]
    assert datetime.fromisoformat(item["opportunity"]["closes_at"]) == INSTANT


def test_a_hidden_item_and_a_most_fitting_item_use_the_same_brief():
    hidden = HiddenItemOut.of(HiddenItem(with_instant(), NOW))
    ranked = ItemOut.of(Item(with_instant(), "A reason.", []))

    assert hidden.opportunity.closes_at == INSTANT
    assert ranked.opportunity.closes_at == INSTANT


def test_a_stored_deadline_reaches_the_answer_as_the_same_instant():
    record = stored.Opportunity(
        id=uuid4(), owner_id=uuid4(), institution_id=uuid4(), title="t", description="d",
        deadline=INSTANT, status="open", created_at=NOW, updated_at=NOW, published_at=NOW,
        requirements=[],
    )  # fmt: skip

    brief = OpportunityBrief.of(eligibility_opportunity(record, {}))

    assert brief.closes_at == INSTANT
    assert brief.model_dump(mode="json")["closes_at"] in {
        "2026-12-19T22:00:00Z",
        "2026-12-19T22:00:00+00:00",
    }


def test_the_api_document_names_the_field_as_a_date_time():
    schema = create_app().openapi()["components"]["schemas"]["OpportunityBrief"]["properties"]

    variants = schema["closes_at"].get("anyOf", [schema["closes_at"]])
    assert {"type": "string", "format": "date-time"} in variants
    assert "closes_at" not in create_app().openapi()["components"]["schemas"][
        "OpportunityBrief"
    ].get("required", [])
