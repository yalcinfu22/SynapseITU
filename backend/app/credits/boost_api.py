"""Private question boost options and explicit mutations."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.auth.current_user import CurrentUser, get_current_user
from app.credits.question_boosts import BoostStatus, QuestionBoosts
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/credits/questions", tags=["credits"])
User = Annotated[CurrentUser, Depends(get_current_user)]
ERRORS = error_responses(401, 403, 404, 409, 422, 503)


class BoostIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    amount: int = Field(strict=True, gt=0, le=2_147_483_647)


def get_question_boosts(request: Request) -> QuestionBoosts:
    service = getattr(request.app.state, "question_boosts", None)
    if service is None:
        raise ApiError(503, "not_configured", "Question boosts are not available.")
    return service


Service = Annotated[QuestionBoosts, Depends(get_question_boosts)]


@router.get("/{question_id}", responses=ERRORS)
async def status(
    question_id: UUID, user: User, service: Service, response: Response
) -> BoostStatus:
    response.headers["Cache-Control"] = "no-store"
    return await service.status(user, question_id)


@router.post("/{question_id}/boost", responses=ERRORS)
async def boost(
    question_id: UUID, body: BoostIn, user: User, service: Service, response: Response
) -> BoostStatus:
    response.headers["Cache-Control"] = "no-store"
    return await service.boost(user, question_id, body.request_id, body.amount)


@router.post("/{question_id}/close", responses=ERRORS)
async def close(question_id: UUID, user: User, service: Service, response: Response) -> BoostStatus:
    response.headers["Cache-Control"] = "no-store"
    return await service.close(user, question_id)
