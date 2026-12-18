"""Authenticated private CV HTTP endpoints (FR-19, FR-71, NFR-06).

Only public CV metadata and the current consent disclosure are
returned to the authenticated student.

Private storage identities, filesystem paths and document content
must never appear in API responses.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from app.auth.current_user import CurrentUser
from app.errors import ApiError, ErrorBody, error_responses
from app.profiles.api import require_verified_student
from app.profiles.cv_consent import (
    CvConsentDisclosure,
    CvConsentError,
)
from app.profiles.cv_models import CvDocumentOut
from app.profiles.cv_pdf import CvPdfError
from app.profiles.cv_service import (
    CvDocumentService,
    CvUploadExpired,
)
from app.profiles.cv_upload import read_cv_upload
from app.profiles.service import ProfileAccessDenied

router = APIRouter(
    prefix="/profiles/me/cv",
    tags=["profiles"],
)

UPLOAD_REQUEST_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "file",
                        "accepted",
                        "consent_version",
                    ],
                    "properties": {
                        "file": {
                            "type": "string",
                            "format": "binary",
                            "description": ("PDF document, maximum 10,000,000 bytes."),
                        },
                        "accepted": {
                            "type": "string",
                            "enum": ["true", "false"],
                            "description": ("Explicit acknowledgment of the processing policy."),
                        },
                        "consent_version": {
                            "type": "string",
                            "minLength": 64,
                            "maxLength": 64,
                            "pattern": "^[0-9a-f]{64}$",
                        },
                    },
                },
            },
        },
    },
}


async def get_cv_service(
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> CvDocumentService:
    """Fail closed until production CV dependencies are configured."""

    raise ApiError(
        503,
        "not_configured",
        "Private CV management is not available yet.",
    )


@contextmanager
def _translate_cv_errors() -> Iterator[None]:
    """Translate expected service failures into sanitized API errors."""

    try:
        yield

    except ProfileAccessDenied:
        raise ApiError(
            403,
            "forbidden",
            "This account cannot manage a private CV.",
        ) from None

    except (OSError, SQLAlchemyError):
        # Raw storage and database exceptions may contain private
        # paths, parameters or other sensitive information.
        raise ApiError(
            503,
            "cv_unavailable",
            "Private CV management is temporarily unavailable.",
        ) from None


@router.get(
    "/consent",
    response_model=CvConsentDisclosure,
    responses=error_responses(401, 403, 503),
)
async def get_my_cv_consent(
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        CvDocumentService,
        Depends(get_cv_service),
    ],
) -> CvConsentDisclosure:
    """Return the processing disclosure required before CV upload."""

    with _translate_cv_errors():
        try:
            disclosure = await service.get_consent_disclosure(
                student.id,
            )

        except CvConsentError as err:
            if err.code != "cv_consent_not_configured":
                raise

            raise ApiError(
                503,
                "cv_consent_not_configured",
                "CV processing consent is not configured.",
            ) from None

    response.headers["Cache-Control"] = "no-store"

    return disclosure


@router.get(
    "",
    response_model=CvDocumentOut,
    responses=error_responses(401, 403, 404, 503),
)
async def get_my_cv(
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        CvDocumentService,
        Depends(get_cv_service),
    ],
) -> CvDocumentOut:
    """Return the authenticated student's current public CV metadata."""

    with _translate_cv_errors():
        document = await service.get(
            student.id,
        )

    if document is None:
        raise ApiError(
            404,
            "cv_not_found",
            "No current CV has been uploaded.",
        )

    response.headers["Cache-Control"] = "no-store"

    return CvDocumentOut.of(document)


@router.post(
    "",
    status_code=201,
    response_model=CvDocumentOut,
    responses={
        **error_responses(401, 403, 409, 422, 503),
        413: {
            "model": ErrorBody,
            "description": "The file or request exceeds the upload limit",
        },
    },
    openapi_extra=UPLOAD_REQUEST_BODY,
)
async def upload_my_cv(
    request: Request,
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        CvDocumentService,
        Depends(get_cv_service),
    ],
) -> CvDocumentOut:
    """Upload or safely replace the authenticated student's CV.

    Authentication and dependency resolution precede body parsing.

    The lifecycle service validates consent, extracts PDF text and
    performs transactional document activation and replacement.
    """

    upload = await read_cv_upload(request)

    with _translate_cv_errors():
        try:
            document = await service.upload(
                student.id,
                content=upload.content,
                consent=upload.consent,
            )

        except CvConsentError as err:
            status = 503 if err.code == "cv_consent_not_configured" else 422

            raise ApiError(
                status,
                err.code,
                str(err),
            ) from None

        except CvPdfError as err:
            if err.code == "pdf_too_large":
                status = 413

            elif err.code in {
                "pdf_processing_timeout",
                "pdf_processing_failed",
            }:
                status = 503

            else:
                status = 422

            raise ApiError(
                status,
                err.code,
                str(err),
            ) from None

        except CvUploadExpired:
            raise ApiError(
                409,
                "cv_upload_expired",
                "The upload reservation expired. Please try again.",
            ) from None

    response.headers["Cache-Control"] = "no-store"

    return CvDocumentOut.of(document)


@router.delete(
    "",
    status_code=204,
    response_class=Response,
    responses=error_responses(401, 403, 503),
)
async def delete_my_cv(
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        CvDocumentService,
        Depends(get_cv_service),
    ],
) -> Response:
    """Logically delete the current CV and schedule private cleanup.

    Repeated deletion succeeds even if no current document exists.

    The response confirms committed metadata deletion, not completed
    asynchronous physical file deletion.
    """

    with _translate_cv_errors():
        await service.delete(
            student.id,
        )

    return Response(
        status_code=204,
        headers={
            "Cache-Control": "no-store",
        },
    )
