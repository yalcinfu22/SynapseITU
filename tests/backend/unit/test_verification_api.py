"""HTTP API of the e-mail verification and the read-only mode (WBS-1.2; FR-02, FR-03; ADR-0004).

The service has its own tests (test_verification_service.py). These tests check the HTTP layer
with a stub service, and the shared check that keeps unverified users read-only (US-05).
"""

from typing import Annotated
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.errors import install_error_handlers
from app.main import create_app
from app.verification.api import get_verification_service
from app.verification.guard import require_verified
from app.verification.ports import TokenCheck
from app.verification.service import Resend

TOKEN = "A" * 43
STUDENT = CurrentUser(id=uuid4(), role="student", verified=False)
VERIFIED = CurrentUser(id=uuid4(), role="owner", verified=True)


class StubVerification:
    def __init__(self, check: TokenCheck = TokenCheck.VERIFIED, resend: Resend = Resend.QUEUED):
        self.check = check
        self.resend_result = resend
        self.tokens: list[str] = []
        self.resent: list[CurrentUser] = []

    async def verify(self, token: str) -> TokenCheck:
        self.tokens.append(token)
        return self.check

    async def resend(self, user: CurrentUser) -> Resend:
        self.resent.append(user)
        return self.resend_result


def client(user: CurrentUser | None, service: StubVerification | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: user
    if service is not None:
        app.dependency_overrides[get_verification_service] = lambda: service
    return TestClient(app)


def error_code(response) -> str:
    return response.json()["error"]["code"]


# ---- POST /auth/verify ---------------------------------------------------------------------


@pytest.mark.parametrize("check", [TokenCheck.VERIFIED, TokenCheck.ALREADY_VERIFIED])
def test_a_valid_link_verifies_without_login(check):
    service = StubVerification(check)
    response = client(None, service).post("/auth/verify", json={"token": TOKEN})
    assert response.status_code == 200
    assert response.json() == {"status": check.value}
    assert service.tokens == [TOKEN]


@pytest.mark.parametrize(
    ("check", "status", "code"),
    [
        (TokenCheck.INVALID, 400, "invalid_token"),
        (TokenCheck.EXPIRED, 400, "token_expired"),
        (TokenCheck.DOMAIN_NOT_ALLOWED, 403, "domain_not_allowed"),
    ],
)
def test_a_refused_link_has_its_error_code(check, status, code):
    response = client(None, StubVerification(check)).post("/auth/verify", json={"token": TOKEN})
    assert response.status_code == status
    assert error_code(response) == code


def test_a_body_without_a_token_is_422():
    response = client(None, StubVerification()).post("/auth/verify", json={})
    assert response.status_code == 422


def test_the_verify_answer_is_not_cached():
    response = client(None, StubVerification()).post("/auth/verify", json={"token": TOKEN})
    assert response.headers["cache-control"] == "no-store"


# ---- POST /auth/verification/resend ------------------------------------------------------------


def test_a_new_link_needs_login():
    response = client(None, StubVerification()).post("/auth/verification/resend")
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("result", "status", "body"),
    [
        (Resend.QUEUED, 202, {"status": "queued"}),
        (Resend.ALREADY_VERIFIED, 200, {"status": "already_verified"}),
    ],
)
def test_a_new_link_is_queued(result, status, body):
    service = StubVerification(resend=result)
    response = client(STUDENT, service).post("/auth/verification/resend")
    assert response.status_code == status
    assert response.json() == body
    assert service.resent == [STUDENT]


def test_a_new_link_too_soon_is_429():
    service = StubVerification(resend=Resend.TOO_SOON)
    response = client(STUDENT, service).post("/auth/verification/resend")
    assert response.status_code == 429
    assert error_code(response) == "resend_too_soon"


def test_without_the_adapters_the_verification_is_not_configured():
    response = client(None).post("/auth/verify", json={"token": TOKEN})
    assert response.status_code == 503
    assert error_code(response) == "not_configured"


# ---- read-only mode (US-05, FR-03) -------------------------------------------------------------


def guarded_app(user: CurrentUser | None) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.post("/apply")
    async def apply(_: Annotated[CurrentUser, Depends(require_verified)]) -> dict:
        return {"ok": True}

    app.dependency_overrides[authenticate] = lambda: user
    return TestClient(app)


def test_an_unverified_user_cannot_act_and_is_told_how_to_verify():
    response = guarded_app(STUDENT).post("/apply")
    assert response.status_code == 403
    assert error_code(response) == "not_verified"
    assert "verification" in response.json()["error"]["message"].lower()


def test_a_verified_user_can_act():
    response = guarded_app(VERIFIED).post("/apply")
    assert response.status_code == 200


def test_the_read_only_check_needs_login():
    assert guarded_app(None).post("/apply").status_code == 401
