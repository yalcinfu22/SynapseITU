"""Independent Discovery HTTP API (WBS-8.3, FR-40–42, UC-08)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.auth.current_user import CurrentUser, get_current_user
from app.discovery.models import DiscoveryAvailability, DiscoveryIn, DiscoveryOut
from app.discovery.privacy import UnsafeSearchText
from app.discovery.ranking import (
    DiscoveryCatalogueInvalid,
    DiscoveryCatalogueTooLarge,
    DiscoveryDispatchUnavailable,
)
from app.discovery.recipient import DiscoveryRecipientDenied
from app.discovery.service import (
    DiscoveryCapacityExceeded,
    DiscoveryInvalidSwitch,
    DiscoveryProcessingDenied,
    DiscoveryService,
)
from app.errors import ApiError, error_responses

router = APIRouter(
    prefix="/discovery",
    tags=["discovery"],
)


async def require_verified_student(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Require an authenticated, active and verified student."""
    if user.role != "student":
        raise ApiError(
            403,
            "forbidden",
            "Only students can use Discovery.",
        )

    if not user.verified:
        raise ApiError(
            403,
            "not_verified",
            "Verify your e-mail address to use Discovery.",
        )

    return user


async def get_discovery_service(
    request: Request,
    _: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
) -> DiscoveryService:
    """Resolve the configured service after checking authentication.

    No production stand-in data is provided when the required
    integration adapters are unavailable.
    """
    service = getattr(
        request.app.state,
        "discovery_service",
        None,
    )

    if service is None:
        raise ApiError(
            503,
            "not_configured",
            "Discovery is not available yet.",
        )

    return service


@router.post(
    "/availability",
    response_model=DiscoveryAvailability,
    responses=error_responses(401, 403, 500, 503),
)
async def discovery_availability(
    service: Annotated[DiscoveryService, Depends(get_discovery_service)],
) -> DiscoveryAvailability:
    """Only verified students can check whether Discovery is available."""
    try:
        return DiscoveryAvailability(enabled=await service.available())
    except (DiscoveryDispatchUnavailable, DiscoveryInvalidSwitch) as err:
        raise ApiError(
            503, "discovery_processing_unavailable", "Discovery is temporarily unavailable."
        ) from err


@router.post(
    "/search",
    response_model=DiscoveryOut,
    status_code=200,
    responses=error_responses(
        401,
        403,
        422,
        500,
        503,
    ),
)
async def search_with_cv_summary(
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        DiscoveryService,
        Depends(get_discovery_service),
    ],
    body: DiscoveryIn | None = None,
) -> DiscoveryOut:
    """Search previously published opportunities using a ready CV summary."""
    request = body if body is not None else DiscoveryIn()

    response.headers["Cache-Control"] = "no-store"

    try:
        return await service.search(
            str(student.id),
            limit=request.limit,
        )
    except (
        DiscoveryProcessingDenied,
        DiscoveryRecipientDenied,
        DiscoveryDispatchUnavailable,
        DiscoveryInvalidSwitch,
    ) as err:
        raise ApiError(
            503,
            "discovery_processing_unavailable",
            "Discovery cannot establish current processing authorization.",
        ) from err
    except (DiscoveryCatalogueTooLarge, DiscoveryCapacityExceeded) as err:
        raise ApiError(
            503,
            "discovery_capacity",
            "Discovery is temporarily unable to process the search.",
        ) from err
    except DiscoveryCatalogueInvalid as err:
        raise ApiError(
            503,
            "discovery_unavailable",
            "Discovery is temporarily unavailable.",
        ) from err
    except UnsafeSearchText as err:
        raise ApiError(
            503,
            "unsafe_search_text",
            "Discovery cannot safely process the available search data.",
        ) from err


@router.post(
    "/interests",
    response_model=DiscoveryOut,
    status_code=200,
    responses=error_responses(
        401,
        403,
        500,
        503,
    ),
)
async def discover_by_interests(
    response: Response,
    student: Annotated[
        CurrentUser,
        Depends(require_verified_student),
    ],
    service: Annotated[
        DiscoveryService,
        Depends(get_discovery_service),
    ],
) -> DiscoveryOut:
    """Find opportunities matching the student's stored interests."""
    response.headers["Cache-Control"] = "no-store"

    try:
        return await service.discover_interests(str(student.id))
    except (
        DiscoveryProcessingDenied,
        DiscoveryRecipientDenied,
        DiscoveryDispatchUnavailable,
        DiscoveryInvalidSwitch,
    ) as err:
        raise ApiError(
            503,
            "discovery_processing_unavailable",
            "Discovery cannot establish current processing authorization.",
        ) from err
    except (DiscoveryCatalogueTooLarge, DiscoveryCapacityExceeded) as err:
        raise ApiError(
            503,
            "discovery_capacity",
            "Discovery is temporarily unable to process the search.",
        ) from err
    except DiscoveryCatalogueInvalid as err:
        raise ApiError(
            503,
            "discovery_unavailable",
            "Discovery is temporarily unavailable.",
        ) from err
    except UnsafeSearchText as err:
        raise ApiError(
            503,
            "unsafe_search_text",
            "Discovery cannot safely process the available search data.",
        ) from err
