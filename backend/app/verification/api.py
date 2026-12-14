"""HTTP API of the e-mail verification (WBS-1.2; FR-02; ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.auth.current_user import CurrentUser, get_current_user
from app.errors import ApiError, error_responses
from app.verification.ports import TokenCheck
from app.verification.service import Resend, VerificationService


async def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(no_store)])


class VerifyIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class StatusOut(BaseModel):
    status: str


async def get_verification_service() -> VerificationService:
    """Replaced when the ports have adapters (the auth persistence of WBS-1.1, #76)."""
    raise ApiError(503, "not_configured", "E-mail verification is not available yet.")


Verification = Annotated[VerificationService, Depends(get_verification_service)]

_REFUSED = {
    TokenCheck.INVALID: (400, "invalid_token", "This link is not valid. Ask for a new link."),
    TokenCheck.EXPIRED: (400, "token_expired", "This link has expired. Ask for a new link."),
    TokenCheck.DOMAIN_NOT_ALLOWED: (
        403,
        "domain_not_allowed",
        "Your e-mail domain is not an institutional domain on the platform, so the account "
        "stays read-only.",
    ),
}


@router.post("/verify", response_model=StatusOut, responses=error_responses(400, 403, 422, 503))
async def verify(body: VerifyIn, verification: Verification) -> StatusOut:
    """Open the link of the verification e-mail (FR-02). No login: the token is the proof."""
    check = await verification.verify(body.token)
    if check in _REFUSED:
        status, code, message = _REFUSED[check]
        raise ApiError(status, code, message)
    return StatusOut(status=check.value)


@router.post(
    "/verification/resend",
    status_code=202,
    response_model=StatusOut,
    responses=error_responses(401, 403, 429, 503),
)
async def resend(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    verification: Verification,
    response: Response,
) -> StatusOut:
    """A new verification link for the logged-in, unverified user (FR-02)."""
    result = await verification.resend(user)
    if result is Resend.TOO_SOON:
        raise ApiError(429, "resend_too_soon", "A new link was sent recently. Try again soon.")
    if result is Resend.ALREADY_VERIFIED:
        response.status_code = 200
    return StatusOut(status=result.value)
