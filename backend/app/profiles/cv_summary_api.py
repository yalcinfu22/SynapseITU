"""Authenticated CV summary endpoint (FR-21)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import SQLAlchemyError

from app.auth.current_user import CurrentUser
from app.cv_summary.models import CvSummaryResult
from app.errors import ApiError, error_responses
from app.profiles.api import require_verified_student
from app.profiles.cv_consent import CvConsentError
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.service import ProfileAccessDenied

router = APIRouter(
    prefix="/profiles/me/cv",
    tags=["profiles"],
)


async def get_cv_summary_reader(
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> CvSummaryReader:
    """Fail closed until production summary dependencies are wired."""

    raise ApiError(
        503,
        "not_configured",
        "CV summary management is not available yet.",
    )


@router.get(
    "/summary",
    response_model=CvSummaryResult,
    responses=error_responses(
        401,
        403,
        404,
        503,
    ),
)
async def get_my_cv_summary(
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    reader: Annotated[
        CvSummaryReader,
        Depends(get_cv_summary_reader),
    ],
) -> CvSummaryResult:
    """Return the authenticated student's current CV summary."""

    try:
        result = await reader.get(
            student.id,
        )

    except ProfileAccessDenied:
        raise ApiError(
            403,
            "forbidden",
            "This account cannot access a private CV summary.",
        ) from None

    except CvConsentError as err:
        if err.code != "cv_consent_not_configured":
            raise

        raise ApiError(
            503,
            "cv_consent_not_configured",
            "CV processing consent is not configured.",
        ) from None

    except (OSError, SQLAlchemyError):
        raise ApiError(
            503,
            "cv_unavailable",
            "CV summary management is temporarily unavailable.",
        ) from None

    if result is None:
        raise ApiError(
            404,
            "cv_not_found",
            "No current CV has been uploaded.",
        )

    response.headers["Cache-Control"] = "no-store"

    return result
