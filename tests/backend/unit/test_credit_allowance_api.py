from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, get_current_user
from app.credits.allowance import CreditOptions
from app.main import create_app

URL = "/credits/ai-allowance"


class Reader:
    def __init__(self) -> None:
        self.student_ids: list[str] = []

    async def options(self, student_id: str) -> CreditOptions:
        self.student_ids.append(student_id)
        return CreditOptions(0, 12, 10, True)


def test_read_uses_the_authenticated_student():
    reader = Reader()
    app = create_app(credit_options_reader=reader)
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    app.dependency_overrides[get_current_user] = lambda: student
    with TestClient(app) as client:
        result = client.get(URL, params={"student_id": str(uuid4())})

    assert result.status_code == 200
    assert result.json() == {
        "remaining_runs": 0,
        "credit_balance": 12,
        "extra_cv_adaptor_run_cost": 10,
        "can_buy_extra_cv_adaptor_run": True,
    }
    assert reader.student_ids == [str(student.id)]


@pytest.mark.parametrize(
    ("user", "status"),
    [
        (None, 401),
        (CurrentUser(uuid4(), "student", False), 403),
        (CurrentUser(uuid4(), "student", True, suspended=True), 403),
        (CurrentUser(uuid4(), "owner", True), 403),
    ],
)
def test_credit_options_rejects_unauthorized_users(user, status):
    reader = Reader()
    app = create_app(credit_options_reader=reader)
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        assert client.get(URL).status_code == status
    assert reader.student_ids == []


def test_credit_options_reports_unconfigured_service():
    app = create_app()
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    app.dependency_overrides[get_current_user] = lambda: student
    with TestClient(app) as client:
        assert client.get(URL).status_code == 503


def test_credit_options_documents_only_its_error_responses():
    responses = create_app().openapi()["paths"][URL]["get"]["responses"]
    assert set(responses) == {"200", "401", "403", "503"}
