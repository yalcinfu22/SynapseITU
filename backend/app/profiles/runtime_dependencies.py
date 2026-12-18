"""Connect profile HTTP dependencies to the configured runtime."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request

from app.auth.current_user import CurrentUser
from app.errors import ApiError
from app.profiles.api import (
    get_profile_service,
    require_verified_student,
)
from app.profiles.cv_api import get_cv_service
from app.profiles.cv_service import CvDocumentService
from app.profiles.cv_summary_api import get_cv_summary_reader
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.runtime import (
    RunningProfileRuntime,
    TransactionalProfileService,
)


def _runtime(
    request: Request,
) -> RunningProfileRuntime:
    runtime = getattr(
        request.app.state,
        "profile_runtime",
        None,
    )

    if runtime is None:
        raise ApiError(
            503,
            "not_configured",
            "Student profile runtime is not available.",
        )

    return runtime


async def provide_profile_service(
    request: Request,
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> TransactionalProfileService:
    runtime = _runtime(request)

    if runtime.profiles is None:
        raise ApiError(
            503,
            "not_configured",
            "Student profiles are not available yet.",
        )

    return runtime.profiles


async def provide_cv_service(
    request: Request,
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> AsyncIterator[CvDocumentService]:
    runtime = _runtime(request)

    if request.method == "POST":
        # This dependency resolves before upload_my_cv reads
        # the multipart request stream.
        with runtime.upload_gate.slot():
            yield runtime.cv_service

    else:
        yield runtime.cv_service


async def provide_cv_summary_reader(
    request: Request,
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> CvSummaryReader:
    return _runtime(request).summary_reader


def install_profile_runtime_dependencies(
    app: FastAPI,
) -> None:
    """Wire the existing API ports without changing their contracts.

    Explicit test overrides can still replace these dependencies.
    Every production provider retains verified-student authorization.
    """

    app.dependency_overrides.setdefault(
        get_profile_service,
        provide_profile_service,
    )

    app.dependency_overrides.setdefault(
        get_cv_service,
        provide_cv_service,
    )

    app.dependency_overrides.setdefault(
        get_cv_summary_reader,
        provide_cv_summary_reader,
    )
