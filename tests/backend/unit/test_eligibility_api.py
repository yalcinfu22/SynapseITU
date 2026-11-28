"""HTTP behaviour of the eligibility search endpoint (WBS-7.1, FR-35, FR-36, UC-06).

``GET /eligibility/opportunities`` follows ADR-0004. The decisions D-EP-0 to D-EP-2 are in the
decision log of issue #46.
"""

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, get_current_user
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
        self.app.dependency_overrides[get_current_user] = self._current
        if configured:
            service = EligibilityService(
                store or InMemoryStore(opportunities(), profiles()), today=lambda: TODAY
            )
            self.app.dependency_overrides[get_eligibility_service] = lambda: service
        self.client = TestClient(self.app, raise_server_exceptions=False)

    async def _current(self) -> CurrentUser:
        if self.user is None:
            return await get_current_user()  # the real dependency: 401
        return self.user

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


@pytest.mark.parametrize("user", [OWNER, ADMIN, SUSPENDED], ids=["owner", "admin", "suspended"])
def test_only_an_active_student_may_search(s, user):
    response = s.get(user=user)
    assert response.status_code == 403 and error_code(response) == "forbidden"


def test_an_unverified_student_may_search(s):
    """Unverified students are read-only (FR-03 limits posts, applications and requests)."""
    assert s.get(user=UNVERIFIED).status_code == 200


# --- Before the stores exist (D-EP-1) --------------------------------------------------------


def test_without_a_store_the_endpoint_answers_503_not_configured():
    response = Session(configured=False).get()
    assert response.status_code == 503 and error_code(response) == "not_configured"


def test_without_a_store_an_anonymous_request_still_gets_401():
    response = Session(configured=False).get(user=None)
    assert response.status_code == 401 and error_code(response) == "not_authenticated"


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
        },
        "verdict": "eligible",
        "blockers": [],
        "unmet": [],
        "cannot_check": [],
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


def test_a_passed_deadline_is_a_blocker(s):
    old = by_id(s.get())["old"]
    assert old["verdict"] == "not_eligible" and old["blockers"] == ["deadline_passed"]
    assert old["opportunity"]["deadline"] == "2026-11-01"


def test_plus_requirements_are_not_in_the_search_result(s):
    """Plus requirements never change the verdict; the AI search shows them (FR-38)."""
    text = s.get().text
    assert '"p1"' not in text and "medical imaging" not in text


# --- Keywords, filters and "eligible only" (FR-35, FR-36) ------------------------------------


def test_keywords_select_the_matching_opportunities(s):
    assert list(by_id(s.get(q="segmentation"))) == ["vision"]


def test_the_institution_filter(s):
    assert list(by_id(s.get(institution="Other University"))) == ["msc"]


def test_eligible_only_keeps_the_eligible_results(s):
    assert list(by_id(s.get(eligible_only="true"))) == ["vision"]


def test_no_result_gives_the_hint_to_relax_the_filters(s):
    response = s.get(q="astronomy")
    assert response.status_code == 200
    assert response.json() == {"items": [], "hint": "relax_filters"}


def test_an_invalid_parameter_gives_422_in_the_unified_format(s):
    response = s.get(eligible_only="perhaps")
    assert response.status_code == 422 and error_code(response) == "validation_failed"


# --- Errors (NFR-19, UC-06 E1, EP-2) ---------------------------------------------------------


def test_a_student_without_a_profile_gets_404_profile_not_found(s):
    response = s.get(user=NO_PROFILE)
    assert response.status_code == 404 and error_code(response) == "profile_not_found"
    assert str(NO_PROFILE.id) not in response.text


def test_a_failing_store_gives_the_unified_500_without_details():
    response = Session(store=BrokenStore(opportunities(), profiles())).get()
    assert response.status_code == 500 and error_code(response) == "internal_error"
    assert "database" not in response.text and "student data" not in response.text


def test_the_endpoint_is_in_the_openapi_document(s):
    """The Design Specification takes the API specification from /openapi.json (WBS-16.3)."""
    operation = s.client.get("/openapi.json").json()["paths"][URL]["get"]
    names = {p["name"] for p in operation["parameters"]}
    assert names == {"q", "institution", "eligible_only"}
