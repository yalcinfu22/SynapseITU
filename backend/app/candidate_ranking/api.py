"""HTTP API of the candidate ranking (WBS-8.4, UC-11; Design Spec 4.5.4, 4.5.5; ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth.current_user import CurrentUser, get_current_user
from app.candidate_ranking.schemas import RankingOut
from app.candidate_ranking.service import CandidateRankingService, NotOwner, OpportunityNotFound
from app.errors import ApiError, error_responses

router = APIRouter(tags=["candidate-ranking"])


async def require_verified_owner(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """An active and verified Opportunity Owner. get_current_user refuses a suspended account."""
    if user.role != "owner":
        raise ApiError(403, "forbidden", "Only opportunity owners can rank candidates.")
    if not user.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address to rank candidates.")
    return user


async def get_ranking_service(
    _: Annotated[CurrentUser, Depends(require_verified_owner)],
) -> CandidateRankingService:
    """Replaced when the opportunities (5.1), applications (6.1), CV summaries (4.2) and
    switches (2.2) have their adapters."""
    raise ApiError(503, "not_configured", "The candidate ranking is not available yet.")


@router.post(
    "/opportunities/{opportunity_id}/candidate-ranking",
    response_model=RankingOut,
    status_code=200,
    responses=error_responses(401, 403, 404, 503),
)
async def rank_candidates(
    opportunity_id: str,
    owner: Annotated[CurrentUser, Depends(require_verified_owner)],
    service: Annotated[CandidateRankingService, Depends(get_ranking_service)],
) -> RankingOut:
    """Rank the open applications of one opportunity with AI (FR-43, US-26).

    The ranking only orders the list; the owner decides on every application (NFR-25).
    The switch off and an AI failure are outcomes, not errors (FR-15, UC-11 E1).
    """
    try:
        result = await service.rank(str(owner.id), opportunity_id)
    except OpportunityNotFound as err:
        raise ApiError(404, "opportunity_not_found", "This opportunity does not exist.") from err
    except NotOwner as err:
        raise ApiError(403, "not_owner", "Only the owner of this opportunity can rank.") from err
    return RankingOut.of(result)
