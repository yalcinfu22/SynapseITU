"""HTTP behaviour of the AI search endpoint (WBS-8.2, FR-38, FR-39, FR-59, UC-07).

``POST /ai-search/runs`` follows ADR-0004. The decisions D-EP-1, D-EP-4 and the condition EP-3
are in the decision log of issue #51.
"""

from uuid import uuid4

import pytest
from conftest import (
    TODAY,
    BrokenStore,
    FakeAllowance,
    FakeSummaries,
    FakeSwitch,
    ScoringLLM,
    ScriptedEmbedder,
    student_world,
)
from fastapi.testclient import TestClient

from app.ai.errors import AIProviderError
from app.ai_search.api import get_ai_search_service
from app.ai_search.service import AISearchService
from app.auth.current_user import CurrentUser, get_current_user
from app.eligibility.service import EligibilityService, InMemoryStore
from app.main import create_app

URL = "/ai-search/runs"
SUMMARY = "Skills: Python, PyTorch. Interests: medical image segmentation."

STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="student", verified=False)
NO_PROFILE = CurrentUser(id=uuid4(), role="student", verified=True)
SUSPENDED = CurrentUser(id=uuid4(), role="student", verified=True, suspended=True)
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
ADMIN = CurrentUser(id=uuid4(), role="admin", verified=True)


class Session:
    """A test client for one logged-in user (None = anonymous), with the AI search on fakes."""

    def __init__(
        self,
        make_ranker,
        *,
        configured: bool = True,
        summary: str | None = SUMMARY,
        switch_on: bool = True,
        runs_left: int = 10,
        store_class=InMemoryStore,
        **ranker_arguments,
    ) -> None:
        opportunities, profile = student_world()
        users = (STUDENT, UNVERIFIED, SUSPENDED, OWNER, ADMIN)
        profiles = [profile.model_copy(update={"student_id": str(u.id)}) for u in users]
        self.store = store_class(opportunities, profiles)
        ranker_arguments.setdefault(
            "similarity", {"Medical image segmentation": 0.9, "Turkish NLP": 0.6}
        )
        self.parts = make_ranker(**ranker_arguments)
        self.allowance = FakeAllowance(runs_left)
        service = AISearchService(
            eligibility=EligibilityService(self.store, today=lambda: TODAY),
            summaries=FakeSummaries(
                {str(u.id): summary for u in (*users, NO_PROFILE)} if summary else {}
            ),
            switch=FakeSwitch(switch_on),
            allowance=self.allowance,
            ranker=self.parts.ranker,
        )
        self.app = create_app()
        self.user: CurrentUser | None = STUDENT
        self.app.dependency_overrides[get_current_user] = self._current
        if configured:
            self.app.dependency_overrides[get_ai_search_service] = lambda: service
        self.client = TestClient(self.app, raise_server_exceptions=False)

    async def _current(self) -> CurrentUser:
        if self.user is None:
            return await get_current_user()  # the real dependency: 401
        return self.user

    def run(self, user: CurrentUser | None = STUDENT, body: dict | None = None):
        self.user = user
        return self.client.post(URL, json={"key": str(uuid4())} if body is None else body)

    @property
    def no_ai_call(self) -> bool:
        return self.parts.llm.calls == [] and self.parts.embedder.calls == []


@pytest.fixture
def session(make_ranker):
    def build(**arguments) -> Session:
        return Session(make_ranker, **arguments)

    return build


def error_code(response) -> str:
    body = response.json()
    assert set(body) == {"error"} and body["error"]["message"]
    return body["error"]["code"]


def ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["opportunity"]["id"] for item in response.json()["items"]]


# --- Who may run the AI search (FR-38, NFR-03, FR-08) ----------------------------------------


def test_no_user_gets_401(session):
    s = session()
    response = s.run(user=None)
    assert response.status_code == 401 and error_code(response) == "not_authenticated"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


@pytest.mark.parametrize("user", [OWNER, ADMIN, SUSPENDED], ids=["owner", "admin", "suspended"])
def test_only_an_active_student_may_run_the_search(session, user):
    s = session()
    response = s.run(user=user)
    assert response.status_code == 403 and error_code(response) == "forbidden"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


def test_an_unverified_student_gets_403_not_verified(session):
    s = session()
    response = s.run(user=UNVERIFIED)
    assert response.status_code == 403 and error_code(response) == "not_verified"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


# --- Before the modules of other owners exist (D-EP-1) ---------------------------------------


def test_without_the_other_modules_the_endpoint_answers_503_not_configured(session):
    response = session(configured=False).run()
    assert response.status_code == 503 and error_code(response) == "not_configured"


def test_without_the_other_modules_an_anonymous_request_still_gets_401(session):
    response = session(configured=False).run(user=None)
    assert response.status_code == 401 and error_code(response) == "not_authenticated"


# --- The request (D-EP-4) --------------------------------------------------------------------


def test_the_key_of_the_request_is_the_key_of_the_reservation(session):
    s = session()
    key = str(uuid4())
    assert s.run(body={"key": key}).status_code == 200
    assert s.allowance.reserve_calls == [(str(STUDENT.id), "ai_search", key)]


@pytest.mark.parametrize("body", [{}, {"key": "not-a-uuid"}, {"key": None}])
def test_a_request_without_a_uuid_key_gets_422(session, body):
    s = session()
    response = s.run(body=body)
    assert response.status_code == 422 and error_code(response) == "validation_failed"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


# --- A ranked result (FR-38, US-34) ----------------------------------------------------------


def test_an_llm_ranking_returns_the_ranked_eligible_opportunities(session):
    s = session(scores={"vision": 90, "nlp": 40})
    response = s.run()
    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "ok" and body["mode"] == "llm"
    assert ids(response) == ["vision", "nlp"]
    assert body["items"][0] == {
        "opportunity": {
            "id": "vision",
            "title": "Medical image segmentation assistant",
            "description": "PyTorch models for MRI segmentation.",
            "institution": "ITU",
            "deadline": None,
        },
        "reason": "Fits vision.",
        "missing_plus": [
            {
                "requirement_id": "p1",
                "rule_type": "skill",
                "threshold": {"skill": "medical imaging"},
                "status": "not_met",
                "reason": "skill_missing",
            },
            {
                "requirement_id": "p2",
                "rule_type": "language",
                "threshold": {"code": "en", "min": "B2"},
                "status": "cannot_check",
                "reason": "missing_profile_data",
            },
        ],
    }
    assert body["items"][1]["missing_plus"] == []
    assert len(s.allowance.settled) == 1 and s.allowance.released == []


def test_the_answer_has_no_must_have_requirement(session):
    """No must-have gap analysis (FR-38): "r1" is a must-have of both results."""
    assert '"r1"' not in session().run().text


@pytest.mark.parametrize(
    ("ranker_arguments", "mode"),
    [
        ({"llm": ScoringLLM(fail_ids={"vision"})}, "similarity"),
        (
            {"embedder": ScriptedEmbedder(error=AIProviderError("down", retryable=True))},
            "full_text",
        ),
    ],
    ids=["llm-fails", "embedding-fails"],
)
def test_a_fallback_is_a_200_with_its_mode_and_no_reasons(session, ranker_arguments, mode):
    s = session(**ranker_arguments)
    response = s.run()
    body = response.json()
    assert response.status_code == 200 and body["outcome"] == "ok" and body["mode"] == mode
    assert sorted(ids(response)) == ["nlp", "vision"]
    assert [item["reason"] for item in body["items"]] == [None, None]
    assert s.allowance.settled == [] and len(s.allowance.released) == 1


# --- The other outcomes are answers, not errors (UC-07 A1, A2; D-EP-4) -----------------------


@pytest.mark.parametrize(
    ("arguments", "outcome"),
    [
        ({"switch_on": False}, "switch_off"),
        ({"summary": None}, "no_cv_summary"),
        ({"runs_left": 0}, "limit_reached"),
    ],
)
def test_an_outcome_without_a_result_is_a_200(session, arguments, outcome):
    s = session(**arguments)
    response = s.run()
    assert response.status_code == 200
    assert response.json() == {"outcome": outcome, "mode": None, "items": []}
    assert s.no_ai_call


def test_an_empty_eligible_pool_is_a_200(session):
    s = session()
    s.store._opportunities.clear()
    response = s.run()
    assert response.status_code == 200
    assert response.json() == {"outcome": "empty_pool", "mode": None, "items": []}
    assert s.allowance.settled == [] and len(s.allowance.released) == 1


# --- Errors (NFR-19, EP-3) -------------------------------------------------------------------


def test_a_student_without_a_profile_gets_404_and_the_reservation_is_released(session):
    s = session()
    response = s.run(user=NO_PROFILE)
    assert response.status_code == 404 and error_code(response) == "profile_not_found"
    assert str(NO_PROFILE.id) not in response.text
    assert s.allowance.settled == [] and len(s.allowance.released) == 1
    assert s.no_ai_call


def test_a_failing_store_gives_the_unified_500_and_releases_the_reservation(session):
    s = session(store_class=BrokenStore)
    response = s.run()
    assert response.status_code == 500 and error_code(response) == "internal_error"
    assert "database" not in response.text
    assert s.allowance.settled == [] and len(s.allowance.released) == 1


def test_no_personal_data_goes_to_the_ai_providers(session):
    """NFR-07: the user id and the request key stay in the backend."""
    s = session()
    key = str(uuid4())
    assert s.run(body={"key": key}).status_code == 200
    sent = s.parts.llm.text + "\n".join(t for call in s.parts.embedder.calls for t in call)
    assert str(STUDENT.id) not in sent and key not in sent


def test_the_endpoint_is_in_the_openapi_document(session):
    """The Design Specification takes the API specification from /openapi.json (WBS-16.3)."""
    operation = session().client.get("/openapi.json").json()["paths"][URL]["post"]
    assert "requestBody" in operation and "200" in operation["responses"]
