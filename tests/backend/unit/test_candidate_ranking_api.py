"""HTTP API of the candidate ranking (WBS-8.4, UC-11; Design Spec 4.5.4, 4.5.5; ADR-0004).

The ranking has its own tests (test_candidate_ranking_service.py). These tests check the HTTP
layer with a stub service: access, status codes, error codes and the body format.
"""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.candidate_ranking.api import get_ranking_service
from app.candidate_ranking.service import (
    Candidate,
    CandidateRanking,
    Evidence,
    Mode,
    NotOwner,
    OpportunityNotFound,
    Outcome,
)
from app.main import create_app

OPPORTUNITY = "opp-1"
URL = f"/opportunities/{OPPORTUNITY}/candidate-ranking"
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
UNVERIFIED_OWNER = CurrentUser(id=uuid4(), role="owner", verified=False)
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)

RANKING = CandidateRanking(
    Outcome.OK,
    Mode.LLM,
    [
        Candidate("app-1", 90, [Evidence("req-python", "Python")], ["req-python"], ["req-english"]),
        Candidate("app-2", not_ranked="no_summary"),
    ],
)


class StubRanking:
    def __init__(self, result: CandidateRanking = RANKING, error: Exception | None = None):
        self.result = result
        self.error = error
        self.asked: list[tuple[str, str]] = []

    async def rank(self, owner_id: str, opportunity_id: str) -> CandidateRanking:
        self.asked.append((owner_id, opportunity_id))
        if self.error:
            raise self.error
        return self.result


def client(user: CurrentUser | None, ranking: StubRanking | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: user
    if ranking is not None:
        app.dependency_overrides[get_ranking_service] = lambda: ranking
    return TestClient(app)


def error_code(response) -> str:
    return response.json()["error"]["code"]


def test_the_owner_gets_the_ranked_list():
    ranking = StubRanking()
    response = client(OWNER, ranking).post(URL)
    assert response.status_code == 200
    assert response.json() == {
        "outcome": "ok",
        "mode": "llm",
        "candidates": [
            {
                "application_id": "app-1",
                "score": 90,
                "evidence": [{"requirement_id": "req-python", "phrase": "Python"}],
                "with_evidence": ["req-python"],
                "without_evidence": ["req-english"],
                "not_ranked": None,
            },
            {
                "application_id": "app-2",
                "score": None,
                "evidence": [],
                "with_evidence": [],
                "without_evidence": [],
                "not_ranked": "no_summary",
            },
        ],
    }
    assert ranking.asked == [(str(OWNER.id), OPPORTUNITY)]


def test_switch_off_is_an_outcome_not_an_error():
    ranking = StubRanking(CandidateRanking(Outcome.SWITCH_OFF, None, []))
    response = client(OWNER, ranking).post(URL)
    assert response.status_code == 200
    assert response.json()["outcome"] == "switch_off"


def test_login_is_required():
    response = client(None, StubRanking()).post(URL)
    assert response.status_code == 401


def test_a_student_cannot_rank():
    response = client(STUDENT, StubRanking()).post(URL)
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


def test_an_unverified_owner_cannot_rank():
    response = client(UNVERIFIED_OWNER, StubRanking()).post(URL)
    assert response.status_code == 403
    assert error_code(response) == "not_verified"


def test_the_opportunity_of_another_owner_is_refused():
    response = client(OWNER, StubRanking(error=NotOwner(OPPORTUNITY))).post(URL)
    assert response.status_code == 403
    assert error_code(response) == "not_owner"


def test_an_unknown_opportunity_is_not_found():
    response = client(OWNER, StubRanking(error=OpportunityNotFound(OPPORTUNITY))).post(URL)
    assert response.status_code == 404
    assert error_code(response) == "opportunity_not_found"


def test_without_the_adapters_the_ranking_is_not_configured():
    response = client(OWNER).post(URL)
    assert response.status_code == 503
    assert error_code(response) == "not_configured"
