"""HTTP behaviour of the AI search endpoint (WBS-8.2, FR-38, FR-39, FR-59, UC-07).

``POST /ai-search/runs`` follows ADR-0004. The decisions D-EP-1, D-EP-4 and the condition EP-3
are in the decision log of issue #51.
"""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from ai_search_fakes import (
    TODAY,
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
from app.ai_search.postgres import PostgresAISearch
from app.ai_search.service import AISearchService
from app.auth.current_user import CurrentUser, authenticate
from app.credits.allowance import AllowancePolicy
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
        self.app.dependency_overrides[authenticate] = self._authenticate
        if configured:
            self.app.dependency_overrides[get_ai_search_service] = lambda: service
        self.client = TestClient(self.app, raise_server_exceptions=False)

    async def _authenticate(self) -> CurrentUser | None:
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


@pytest.mark.parametrize(
    "user, expected_code",
    [(OWNER, "forbidden"), (ADMIN, "forbidden"), (SUSPENDED, "account_suspended")],
    ids=["owner", "admin", "suspended"],
)
def test_only_an_active_student_may_run_the_search(session, user, expected_code):
    """A suspended account is refused by the current-user dependency (ADR-0004, FR-05)."""
    s = session()
    response = s.run(user=user)
    assert response.status_code == 403 and error_code(response) == expected_code
    assert s.allowance.reserve_calls == [] and s.no_ai_call


def test_an_unverified_student_gets_403_not_verified(session):
    s = session()
    response = s.run(user=UNVERIFIED)
    assert response.status_code == 403 and error_code(response) == "not_verified"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


# --- Before the modules of other owners exist (D-EP-1) ---------------------------------------


def test_without_the_other_modules_the_endpoint_answers_503_not_configured(session):
    s = session(configured=False)
    response = s.run()
    assert response.status_code == 503 and error_code(response) == "not_configured"
    documented = s.app.openapi()["paths"][URL]["post"]["responses"]
    assert set(documented) == {"200", "401", "403", "404", "409", "422", "503"}


# --- The request (D-EP-4) --------------------------------------------------------------------


def test_the_key_of_the_request_is_the_key_of_the_reservation(session):
    s = session()
    key = str(uuid4())
    assert s.run(body={"key": key}).status_code == 200
    assert s.allowance.reserve_calls == [(str(STUDENT.id), "ai_search", key)]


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
            "closes_at": None,
            "work_time": None,
            "location_type": None,
            "city": None,
            "tags": [],
            "institution_kind": None,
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
        ({}, "empty_pool"),
    ],
)
def test_an_outcome_without_a_result_is_a_200(session, arguments, outcome):
    s = session(**arguments)
    if outcome == "empty_pool":
        s.store._opportunities.clear()
    response = s.run()
    assert response.status_code == 200
    assert response.json() == {
        "outcome": outcome,
        "mode": None,
        "items": [],
        "hidden_eligible": 0,
    }
    assert s.no_ai_call and s.allowance.settled == []
    # Only the empty pool had a reservation, and it is released.
    assert len(s.allowance.released) == (1 if outcome == "empty_pool" else 0)


# --- Errors (NFR-19, EP-3) -------------------------------------------------------------------


def test_a_student_without_a_profile_gets_404_and_the_reservation_is_released(session):
    s = session()
    response = s.run(user=NO_PROFILE)
    assert response.status_code == 404 and error_code(response) == "profile_not_found"
    assert str(NO_PROFILE.id) not in response.text
    assert s.allowance.settled == [] and len(s.allowance.released) == 1
    assert s.no_ai_call


@pytest.mark.parametrize("already_claimed", [False, True])
def test_configured_postgres_allowance_is_shared_by_search_and_credit_options(
    make_ranker, already_claimed
):
    pool = AsyncMock()
    other_reservation = uuid4()

    def fetchval(query, *args):
        if "reserve_ai_allowance" in query:
            # p_id, the sixth parameter: the claim ID of this call.
            return other_reservation if already_claimed else args[5]
        return True if "finish_ai_allowance" in query else 0

    pool.fetchval.side_effect = fetchval
    _, profile = student_world()
    eligibility = EligibilityService(
        InMemoryStore([], [profile.model_copy(update={"student_id": str(STUDENT.id)})]),
        today=lambda: TODAY,
    )
    app = create_app(
        postgres_ai_search=PostgresAISearch(
            pool=pool,
            settings=AsyncMock(return_value=AllowancePolicy(monthly_limit=1)),
            credit_balance=AsyncMock(return_value=0),
            eligibility=eligibility,
            summaries=FakeSummaries({str(STUDENT.id): SUMMARY}),
            switch=FakeSwitch(True),
            ranker=make_ranker().ranker,
        ),
    )
    app.dependency_overrides[authenticate] = lambda: STUDENT
    with TestClient(app) as client:
        search = client.post(URL, json={"key": str(uuid4())})
        options = client.get("/credits/ai-allowance")

    assert options.status_code == 200 and options.json()["remaining_runs"] == 1
    reserve, *finishes, usage = pool.fetchval.await_args_list
    assert reserve.args[1] == usage.args[1] == STUDENT.id
    if already_claimed:
        assert search.status_code == 409
        assert error_code(search) == "ai_search_request_already_claimed"
        assert finishes == []
    else:
        assert search.status_code == 200 and search.json()["outcome"] == "empty_pool"
        [release] = finishes
        assert release.args[1:] == (reserve.args[6], False)


# --- The language of the reasons (NFR-16: Turkish and English) -------------------------------


@pytest.mark.parametrize(
    ("language", "word", "example"),
    [
        (None, "English", "Your Python skill"),
        ("en", "English", "Your Python skill"),
        ("tr", "Turkish", "Python beceriniz"),
    ],
)
def test_the_reasons_are_asked_in_the_language_of_the_page(session, language, word, example):
    s = session()
    body = {"key": str(uuid4())} | ({"language": language} if language else {})

    assert s.run(body=body).json()["outcome"] == "ok"
    system = s.parts.llm.calls[-1]["messages"][0]
    assert system["role"] == "system"
    assert system["content"].endswith(f"Write each reason in {word}.")
    # The student reads the reason: it speaks to the student, with an example in the language.
    assert "second person" in system["content"] and example in system["content"]


def test_a_language_that_the_platform_does_not_have_is_refused(session):
    s = session()
    response = s.run(body={"key": str(uuid4()), "language": "de"})

    assert response.status_code == 422 and error_code(response) == "validation_failed"
    assert s.allowance.reserve_calls == [] and s.no_ai_call


class KeyErrorStore(InMemoryStore):
    """An adapter fault that is a LookupError too: a missing key in its own data."""

    async def open_opportunities(self):
        raise KeyError("institution_id")


def test_a_lookup_error_of_an_adapter_is_a_500_not_profile_not_found(session):
    # Only a missing profile is "profile_not_found". The student has a profile here.
    s = session(store_class=KeyErrorStore)
    response = s.run()
    assert response.status_code == 500 and error_code(response) == "internal_error"
    assert "institution_id" not in response.text
    assert s.allowance.settled == [] and len(s.allowance.released) == 1
