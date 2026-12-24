"""HTTP routes of the Questions & Discussions boards (WBS-9.1). Conventions: ADR-0004.

Each route lists only the errors it can return (Design Specification, Section 6.2). Every
route answers 503 ``not_configured`` while no storage is configured (Design Spec, Section 2,
R3). A 422 on a route with an ID also covers an ID that is not a UUID.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.auth.current_user import CurrentUser, get_current_user, get_optional_user
from app.boards.models import ThreadKind
from app.boards.schemas import (
    AcceptedAnswerOut,
    AnswerAccept,
    BoardOut,
    PostOut,
    ReplyCreate,
    ReportCreate,
    ReportOut,
    ThreadCreate,
    ThreadList,
    ThreadOut,
    ThreadSummaryOut,
    VoteCreate,
    VoteOut,
)
from app.boards.service import BoardService
from app.errors import ApiError, error_responses

router = APIRouter(tags=["boards"])


def get_board_service(request: Request) -> BoardService:
    service = request.app.state.board_service
    if service is None:
        raise ApiError(503, "not_configured", "The boards are not available yet.")
    return service


Service = Annotated[BoardService, Depends(get_board_service)]
User = Annotated[CurrentUser, Depends(get_current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]


# --- Boards: anyone can read them, without an account (FR-46) ---


@router.get("/boards/general", responses=error_responses(503))
async def get_general_board(service: Service) -> BoardOut:
    return BoardOut.of(await service.general_board())


@router.get("/boards/institutions/{institution_id}", responses=error_responses(404, 422, 503))
async def get_institution_board(institution_id: UUID, service: Service) -> BoardOut:
    return BoardOut.of(await service.institution_board(institution_id))


@router.get("/boards/opportunities/{opportunity_id}", responses=error_responses(404, 422, 503))
async def get_opportunity_board(opportunity_id: UUID, service: Service) -> BoardOut:
    """Only a published opportunity has a board (FR-27)."""
    return BoardOut.of(await service.opportunity_board(opportunity_id))


@router.get("/boards/{board_id}/threads", responses=error_responses(404, 422, 503))
async def list_threads(
    board_id: UUID,
    user: OptionalUser,
    service: Service,
    kind: Annotated[ThreadKind, Query(description="The tab: questions or discussions")],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ThreadList:
    """The visible threads of one tab, active boosts first, then newest."""
    summaries = await service.list_threads(board_id, kind, limit=limit, offset=offset, viewer=user)
    return ThreadList(items=[ThreadSummaryOut.of(s) for s in summaries])


@router.get("/posts/{post_id}", responses=error_responses(404, 422, 503))
async def get_thread(post_id: UUID, user: OptionalUser, service: Service) -> ThreadOut:
    """The thread that contains the post (a question or discussion, or one of its replies).
    A logged-in reader also sees their own vote on each post."""
    return ThreadOut.of(await service.get_thread(post_id, user))


# --- Posting: verified users, published without an AI check (FR-47) ---


@router.post(
    "/boards/{board_id}/threads",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 422, 503),
)
async def create_thread(
    board_id: UUID, data: ThreadCreate, user: User, service: Service
) -> PostOut:
    """Ask a question or start a discussion."""
    return PostOut.of(await service.create_thread(user, board_id, data))


@router.post(
    "/posts/{post_id}/replies",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
async def reply(post_id: UUID, data: ReplyCreate, user: User, service: Service) -> PostOut:
    """Reply to a question or discussion (one level: not to a reply)."""
    reply, owner_answer = await service.reply_with_owner_answer(user, post_id, data)
    return PostOut.of(reply, owner_answer=owner_answer)


# --- Votes, best answers and reports (FR-48, FR-49, FR-51) ---


@router.post("/posts/{post_id}/votes", responses=error_responses(401, 403, 404, 409, 422, 503))
async def vote(post_id: UUID, data: VoteCreate, user: User, service: Service) -> VoteOut:
    """Vote +1 or -1. The same value again withdraws the vote; not on one's own post."""
    result = await service.vote(user, post_id, data)
    return VoteOut(post_id=result.post_id, score=result.score, my_vote=result.my_vote)


@router.post(
    "/posts/{post_id}/accepted-answer", responses=error_responses(401, 403, 404, 409, 422, 503)
)
async def accept_answer(
    post_id: UUID, data: AnswerAccept, user: User, service: Service
) -> AcceptedAnswerOut:
    """The asker chooses the best answer of their question, once."""
    question, answer = await service.accept_answer(user, post_id, data)
    return AcceptedAnswerOut(question_id=question.id, answer_id=answer.id)


@router.post(
    "/posts/{post_id}/reports",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
async def report(post_id: UUID, data: ReportCreate, user: User, service: Service) -> ReportOut:
    """Report a post to the admin queue, once per reporter and post."""
    return ReportOut.of(await service.report(user, post_id, data))
