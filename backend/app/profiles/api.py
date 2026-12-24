"""Student profile HTTP endpoints (FR-17, FR-18, ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.auth.current_user import CurrentUser, get_current_user
from app.errors import ApiError, error_responses
from app.profiles.schemas import ProfileOut
from app.profiles.service import ProfileAccessDenied, ProfileService
from app.profiles.updates import ProfileUpdate

router = APIRouter(
    prefix="/profiles",
    tags=["profiles"],
)


async def require_verified_student(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Only active, verified students can manage their profiles."""
    if user.role != "student":
        raise ApiError(
            403,
            "forbidden",
            "Only students can manage student profiles.",
        )

    if not user.verified:
        raise ApiError(
            403,
            "not_verified",
            "Verify your e-mail address to manage your profile.",
        )

    return user


async def get_profile_service(
    _: Annotated[CurrentUser, Depends(require_verified_student)],
) -> ProfileService:
    """Fail closed until production persistence and rewards are wired."""
    raise ApiError(
        503,
        "not_configured",
        "Student profiles are not available yet.",
    )


@router.get(
    "/me",
    response_model=ProfileOut,
    responses=error_responses(401, 403, 503),
)
async def get_my_profile(
    response: Response,
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> ProfileOut:
    """Return the authenticated student's profile."""
    try:
        result = await service.get(student.id)
    except ProfileAccessDenied as err:
        raise ApiError(
            403,
            "forbidden",
            "This account cannot access a student profile.",
        ) from err

    response.headers["Cache-Control"] = "no-store"

    return ProfileOut.of(result)


@router.patch(
    "/me",
    response_model=ProfileOut,
    responses=error_responses(401, 403, 422, 503),
)
async def update_my_profile(
    data: ProfileUpdate,
    response: Response,
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> ProfileOut:
    """Replace supplied sections of the current student's profile."""
    try:
        result = await service.update(student.id, data)
    except ProfileAccessDenied as err:
        raise ApiError(
            403,
            "forbidden",
            "This account cannot update a student profile.",
        ) from err

    response.headers["Cache-Control"] = "no-store"

    return ProfileOut.of(result)
