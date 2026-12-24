"""HTTP behaviour of the application endpoints (WBS-6.1, ADR-0004)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from user_directory_fakes import KnownUsers, known

from app.applications.interest_service import InterestRequestService
from app.applications.repository import (
    InMemoryApplicationRepository,
    InMemoryInterestRequestRepository,
    InMemoryPeople,
)
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.models import Profile
from app.main import create_app
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService

ITU = uuid4()
OWNER = known(CurrentUser(id=uuid4(), role="owner", verified=True))
STUDENT = known(CurrentUser(id=uuid4(), role="student", verified=True))


class Profiles:
    async def profile(self, student_id):
        return Profile(student_id=str(student_id), skills=["PyTorch"])


class Session:
    def __init__(self, profiles=True):
        opportunities = OpportunityService(InMemoryOpportunityRepository(institutions=[ITU]))
        self.people = InMemoryPeople({STUDENT.id: "Ayşe Yılmaz"})
        applications = ApplicationService(
            InMemoryApplicationRepository(),
            opportunities,
            profiles=Profiles() if profiles else None,
            people=self.people,
        )
        interest = InterestRequestService(
            InMemoryInterestRequestRepository(), opportunities, directory=KnownUsers()
        )
        self.app = create_app(
            opportunity_service=opportunities,
            application_service=applications,
            interest_request_service=interest,
        )
        self.user = None
        self.app.dependency_overrides[authenticate] = lambda: self.user
        self.client = TestClient(self.app)

    def as_(self, user):
        self.user = user
        return self.client


@pytest.fixture
def s():
    return Session()


def opportunity(s):
    resp = s.as_(OWNER).post(
        "/opportunities",
        json={
            "title": "RA",
            "description": "Lab.",
            "institution_id": str(ITU),
            "deadline": (datetime.now(UTC) + timedelta(days=9)).isoformat(),
            "requirements": [{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
            "publish": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_apply_is_201_then_200_with_the_same_application(s):
    opportunity_id = opportunity(s)
    first = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications")
    assert first.status_code == 201
    assert first.json()["status"] == "submitted"
    assert first.json()["history"][0]["new_status"] == "submitted"
    again = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications")
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]


def test_the_owner_decides_and_the_student_sees_it(s):
    opportunity_id = opportunity(s)
    application = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications").json()
    listed = s.as_(OWNER).get(f"/opportunities/{opportunity_id}/applications").json()
    assert [a["id"] for a in listed["items"]] == [application["id"]]
    changed = s.as_(OWNER).post(
        f"/applications/{application['id']}/status", json={"status": "accepted"}
    )
    assert changed.status_code == 200
    mine = s.as_(STUDENT).get("/applications/mine").json()["items"][0]
    assert mine["status"] == "accepted"
    assert [h["new_status"] for h in mine["history"]] == ["submitted", "accepted"]


def test_the_owner_sees_names_and_the_members_route_hides_them_from_outsiders(s):
    opportunity_id = opportunity(s)
    s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications")
    (listed,) = s.as_(OWNER).get(f"/opportunities/{opportunity_id}/applications").json()["items"]
    assert listed["student_name"] == "Ayşe Yılmaz"
    assert s.as_(STUDENT).get("/applications/mine").json()["items"][0]["student_name"] is None

    s.people.memberships.append((STUDENT.id, UUID(opportunity_id), datetime.now(UTC).date(), None))
    path = f"/opportunities/{opportunity_id}/members"
    insider = s.as_(OWNER).get(path)
    assert insider.status_code == 200, insider.text
    assert insider.json() == {
        "count": 1,
        "members": [{"name": "Ayşe Yılmaz", "since": datetime.now(UTC).date().isoformat()}],
    }
    assert s.as_(STUDENT).get(path).json()["members"][0]["name"] == "Ayşe Yılmaz"
    stranger = CurrentUser(id=uuid4(), role="student", verified=True)
    for viewer in (stranger, None):
        assert s.as_(viewer).get(path).json() == {"count": 1, "members": None}
    assert s.as_(None).get(f"/opportunities/{uuid4()}/members").status_code == 404


def test_errors_use_the_unified_format(s):
    opportunity_id = opportunity(s)
    application = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications").json()
    wrong_side = s.as_(STUDENT).post(
        f"/applications/{application['id']}/status", json={"status": "accepted"}
    )
    assert wrong_side.status_code == 403
    assert wrong_side.json()["error"]["code"] == "not_owner"
    bad_value = s.as_(OWNER).post(
        f"/applications/{application['id']}/status", json={"status": "submitted"}
    )
    assert bad_value.status_code == 422
    stranger = CurrentUser(id=uuid4(), role="student", verified=True)
    assert s.as_(stranger).get(f"/applications/{application['id']}").status_code == 404
    assert s.as_(None).get("/applications/mine").status_code == 401


def test_without_profiles_applying_answers_503():
    s = Session(profiles=False)
    opportunity_id = opportunity(s)
    resp = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/applications")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "not_configured"


def test_without_storage_every_application_route_answers_503():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    resp = TestClient(app).get("/applications/mine")
    assert resp.status_code == 503


@pytest.mark.parametrize(
    ("method", "path", "errors"),
    [
        (
            "post",
            "/opportunities/{opportunity_id}/applications",
            {"401", "403", "404", "409", "422", "503"},
        ),
        ("get", "/applications/mine", {"401", "403", "503"}),
        (
            "get",
            "/opportunities/{opportunity_id}/applications",
            {"401", "403", "404", "422", "503"},
        ),
        ("get", "/applications/{application_id}", {"401", "403", "404", "422", "503"}),
        (
            "post",
            "/applications/{application_id}/status",
            {"401", "403", "404", "409", "422", "503"},
        ),
        (
            "post",
            "/opportunities/{opportunity_id}/interest-requests",
            {"401", "403", "404", "409", "422", "503"},
        ),
        ("get", "/interest-requests/mine", {"401", "403", "503"}),
        ("get", "/interest-requests/{request_id}", {"401", "403", "404", "422", "503"}),
        (
            "post",
            "/interest-requests/{request_id}/decision",
            {"401", "403", "404", "409", "422", "503"},
        ),
    ],
)
def test_each_route_documents_only_the_errors_it_returns(s, method, path, errors):
    responses = s.client.get("/openapi.json").json()["paths"][path][method]["responses"]
    assert {code for code in responses if code[0] in "45"} == errors


# --- Interest requests (FR-33) ---


def test_interest_request_send_answer_and_list(s):
    opportunity_id = opportunity(s)
    sent = s.as_(STUDENT).post(
        f"/opportunities/{opportunity_id}/interest-requests", json={"message": "Hello."}
    )
    assert sent.status_code == 201
    assert (sent.json()["status"], sent.json()["initiator"]) == ("pending", "student")
    again = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/interest-requests", json={})
    assert again.status_code == 200 and again.json()["id"] == sent.json()["id"]
    answered = s.as_(OWNER).post(
        f"/interest-requests/{sent.json()['id']}/decision", json={"decision": "accepted"}
    )
    assert answered.status_code == 200 and answered.json()["status"] == "accepted"
    mine = s.as_(OWNER).get("/interest-requests/mine").json()["items"]
    assert [r["id"] for r in mine] == [sent.json()["id"]]


def test_interest_request_errors(s):
    opportunity_id = opportunity(s)
    missing = s.as_(OWNER).post(f"/opportunities/{opportunity_id}/interest-requests", json={})
    assert missing.status_code == 422
    assert missing.json()["error"]["fields"][0]["field"] == "student_id"
    sent = s.as_(STUDENT).post(f"/opportunities/{opportunity_id}/interest-requests", json={})
    wrong_side = s.as_(STUDENT).post(
        f"/interest-requests/{sent.json()['id']}/decision", json={"decision": "accepted"}
    )
    assert wrong_side.status_code == 403
    assert wrong_side.json()["error"]["code"] == "not_receiver"
