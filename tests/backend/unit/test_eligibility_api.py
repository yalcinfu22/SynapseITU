"""HTTP behaviour of the eligibility search endpoint (WBS-7.1, FR-35, FR-36, UC-06).

``GET /eligibility/opportunities`` follows ADR-0004. The decisions D-EP-0 to D-EP-2 are in the
decision log of issue #46.
"""

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.api import get_eligibility_service
from app.eligibility.models import Education, Opportunity, Profile, Requirement
from app.eligibility.service import EligibilityService, InMemoryStore
from app.main import create_app

URL = "/eligibility/opportunities"
TODAY = date(2026, 11, 28)

STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="student", verified=False)
NO_PROFILE = CurrentUser(id=uuid4(), role="student", verified=True)
SUSPENDED = CurrentUser(id=uuid4(), role="student", verified=True, suspended=True)
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
ADMIN = CurrentUser(id=uuid4(), role="admin", verified=True)


def requirement(rid: str, rule_type: str, must_have: bool = True, **threshold) -> Requirement:
    return Requirement(id=rid, rule_type=rule_type, threshold=threshold, must_have=must_have)


def opportunities() -> list[Opportunity]:
    return [
        Opportunity(
            id="vision",
            title="Medical image segmentation assistant",
            description="PyTorch models for MRI segmentation.",
            institution="ITU",
            deadline=date(2026, 12, 31),
            requirements=[
                requirement("r1", "skill", skill="PyTorch"),
                requirement("p1", "skill", must_have=False, skill="medical imaging"),
            ],
        ),
        Opportunity(
            id="nlp",
            title="Turkish NLP intern",
            description="Text classification for Turkish.",
            institution="ITU",
            requirements=[requirement("r1", "language", code="tr", min="C1")],
        ),
        Opportunity(
            id="msc",
            title="MSc position in power systems",
            description="Grid stability research.",
            institution="Other University",
            requirements=[
                requirement("r1", "degree_level", min="bachelor"),
                requirement("r2", "skill", skill="MATLAB"),
            ],
        ),
        Opportunity(
            id="old",
            title="Summer school assistant",
            description="Help in the summer school.",
            institution="ITU",
            deadline=date(2026, 11, 1),
        ),
        Opportunity(
            id="closed",
            title="Closed vision position",
            description="PyTorch.",
            institution="ITU",
            status="closed",
        ),
    ]


def profiles() -> list[Profile]:
    return [
        Profile(
            student_id=str(user.id),
            education=[Education(degree_level="bachelor_student", field="Computer Engineering")],
            skills=["Python", "PyTorch"],
        )
        for user in (STUDENT, UNVERIFIED, SUSPENDED, OWNER, ADMIN)
    ]


class BrokenStore(InMemoryStore):
    async def open_opportunities(self):
        raise RuntimeError("database is down: student data")


class Session:
    """A test client whose logged-in user can be changed (None = anonymous)."""

    def __init__(self, store=None, configured: bool = True) -> None:
        self.app = create_app()
        self.user: CurrentUser | None = STUDENT
        self.app.dependency_overrides[authenticate] = lambda: self.user
        if configured:
            service = EligibilityService(
                store or InMemoryStore(opportunities(), profiles()), today=lambda: TODAY
            )
            self.app.dependency_overrides[get_eligibility_service] = lambda: service
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def get(self, user: CurrentUser | None = STUDENT, **params):
        self.user = user
        return self.client.get(URL, params=params)


@pytest.fixture
def s() -> Session:
    return Session()


def by_id(response) -> dict[str, dict]:
    assert response.status_code == 200, response.text
    return {item["opportunity"]["id"]: item for item in response.json()["items"]}


def error_code(response) -> str:
    body = response.json()
    assert set(body) == {"error"} and body["error"]["message"]
    return body["error"]["code"]


# --- Who may search (NFR-03, FR-08) ----------------------------------------------------------


def test_no_user_gets_401(s):
    response = s.get(user=None)
    assert response.status_code == 401 and error_code(response) == "not_authenticated"


@pytest.mark.parametrize(
    ("user", "code"),
    [(OWNER, "forbidden"), (ADMIN, "forbidden"), (SUSPENDED, "account_suspended")],
    ids=["owner", "admin", "suspended"],
)
def test_only_an_active_student_may_search(s, user, code):
    """A suspended account is refused by the current-user dependency (ADR-0004, FR-05)."""
    response = s.get(user=user)
    assert response.status_code == 403 and error_code(response) == code


def test_an_unverified_student_may_search(s):
    """Unverified students are read-only (FR-03 limits posts, applications and requests)."""
    assert s.get(user=UNVERIFIED).status_code == 200


# --- Before the stores exist (D-EP-1) --------------------------------------------------------


def test_without_a_store_the_endpoint_answers_503_not_configured():
    session = Session(configured=False)
    response = session.get()
    assert response.status_code == 503 and error_code(response) == "not_configured"
    # The API specification lists the statuses that the route really returns, 503 included.
    spec = session.app.openapi()
    assert set(spec["paths"][URL]["get"]["responses"]) == {"200", "401", "403", "404", "422", "503"}
    # Each schema of this module has one name of its own in the specification.
    item = spec["components"]["schemas"]["SearchItemOut"]["properties"]
    assert item["opportunity"]["$ref"] == "#/components/schemas/OpportunityBrief"
    assert item["unmet"]["items"]["$ref"] == "#/components/schemas/RequirementResult"


# --- The result list (FR-35, FR-36) ----------------------------------------------------------


def test_the_search_lists_the_open_opportunities_with_a_verdict(s):
    response = s.get()
    items = by_id(response)
    assert list(items) == ["vision", "nlp", "msc", "old"]  # "closed" is not in the search
    assert {i: item["verdict"] for i, item in items.items()} == {
        "vision": "eligible",
        "nlp": "cannot_check",
        "msc": "not_eligible",
        "old": "not_eligible",
    }
    assert response.json()["hint"] is None


def test_an_eligible_result_has_the_opportunity_fields_and_no_reasons(s):
    assert by_id(s.get())["vision"] == {
        "opportunity": {
            "id": "vision",
            "title": "Medical image segmentation assistant",
            "description": "PyTorch models for MRI segmentation.",
            "institution": "ITU",
            "deadline": "2026-12-31",
            "closes_at": None,  # this store has only the day
            "work_time": None,
            "location_type": None,
            "city": None,
            "tags": [],
            "institution_kind": None,
        },
        "verdict": "eligible",
        "blockers": [],
        "unmet": [],
        "cannot_check": [],
        "hidden": False,
    }


def test_a_not_eligible_result_has_one_reason_for_each_unmet_requirement(s):
    msc = by_id(s.get())["msc"]
    assert msc["unmet"] == [
        {
            "requirement_id": "r1",
            "rule_type": "degree_level",
            "threshold": {"min": "bachelor"},
            "status": "not_met",
            "reason": "degree_too_low",
        },
        {
            "requirement_id": "r2",
            "rule_type": "skill",
            "threshold": {"skill": "MATLAB"},
            "status": "not_met",
            "reason": "skill_missing",
        },
    ]
    assert msc["cannot_check"] == [] and msc["blockers"] == []


def test_a_requirement_without_profile_data_is_marked_cannot_check(s):
    nlp = by_id(s.get())["nlp"]
    assert nlp["cannot_check"] == [
        {
            "requirement_id": "r1",
            "rule_type": "language",
            "threshold": {"code": "tr", "min": "C1"},
            "status": "cannot_check",
            "reason": "missing_profile_data",
        }
    ]
    assert nlp["unmet"] == []


# --- Keywords, filters and "eligible only" (FR-35, FR-36) ------------------------------------


def test_no_result_gives_the_hint_to_relax_the_filters(s):
    response = s.get(q="astronomy")
    assert response.status_code == 200
    assert response.json() == {"items": [], "hint": "relax_filters", "work_time_preference": None}


# --- Errors (NFR-19, UC-06 E1, EP-2) ---------------------------------------------------------


def test_a_student_without_a_profile_gets_404_profile_not_found(s):
    response = s.get(user=NO_PROFILE)
    assert response.status_code == 404 and error_code(response) == "profile_not_found"
    assert str(NO_PROFILE.id) not in response.text


def test_a_failing_store_gives_the_unified_500_without_details():
    response = Session(store=BrokenStore(opportunities(), profiles())).get()
    assert response.status_code == 500 and error_code(response) == "internal_error"
    assert "database" not in response.text and "student data" not in response.text


class KeyErrorStore(InMemoryStore):
    """An adapter fault that is a LookupError too: a missing key in its own data."""

    async def open_opportunities(self):
        raise KeyError("institution_id")


def test_a_lookup_error_of_an_adapter_is_a_500_not_profile_not_found():
    # Only a missing profile is "profile_not_found". The student has a profile here.
    response = Session(store=KeyErrorStore(opportunities(), profiles())).get()
    assert response.status_code == 500 and error_code(response) == "internal_error"
    assert "institution_id" not in response.text


# --- Keywords, filters and "eligible only" in one test (FR-35, FR-36) ------------------------


def test_keywords_the_institution_filter_and_eligible_only(s):
    assert list(by_id(s.get(q="segmentation"))) == ["vision"]
    assert list(by_id(s.get(institution="Other University"))) == ["msc"]
    assert list(by_id(s.get(eligible_only="true"))) == ["vision"]
