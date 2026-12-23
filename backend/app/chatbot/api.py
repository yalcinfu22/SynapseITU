"""HTTP API of the chatbot (WBS-10.3, UC-15; Design Spec 4.5.4, 4.5.5; ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.auth.current_user import CurrentUser, get_current_user
from app.chatbot.schemas import HistoryMessageOut, HistoryOut, SendIn, SendOut, StartOut
from app.chatbot.service import ChatService, ChatUnavailable, ConversationNotFound
from app.errors import ApiError, error_responses


async def no_store(response: Response) -> None:
    """Conversations are private: the browser and proxies keep no copy (#95 review). The error
    bodies of this router have only fixed texts."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/chat", tags=["chat"], dependencies=[Depends(no_store)])

ERRORS = error_responses(401, 403, 404, 409, 422, 503)


async def require_chat_student(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """An active and verified Student: the chat uses AI runs, like the AI search (FR-38).
    get_current_user already refuses a suspended account."""
    if user.role != "student":
        raise ApiError(403, "forbidden", "Only students can use the chatbot.")
    if not user.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address to use the chatbot.")
    return user


async def get_chat_service(
    _: Annotated[CurrentUser, Depends(require_chat_student)],
    request: Request,
) -> ChatService:
    """Use the configured real runtime; otherwise fail closed without stand-in data (R3)."""
    service = getattr(request.app.state, "chat_service", None)
    if service is None:
        raise ApiError(503, "not_configured", "The chatbot is not available yet.")
    return service


Student = Annotated[CurrentUser, Depends(require_chat_student)]
Chat = Annotated[ChatService, Depends(get_chat_service)]


def _not_found(err: ConversationNotFound) -> ApiError:
    return ApiError(404, "conversation_not_found", "This conversation does not exist.")


@router.post(
    "/conversations",
    status_code=201,
    response_model=StartOut,
    responses=error_responses(401, 403, 409, 503),
)
async def start_conversation(student: Student, chat: Chat) -> StartOut:
    """An empty conversation (no AI run). The page starts one before the first question, so a
    failed first question stays in its conversation and "Try again" answers it (FR-54)."""
    return StartOut(conversation_id=await chat.start(str(student.id)))


@router.post("/messages", response_model=SendOut, responses=ERRORS)
async def send_message(body: SendIn, student: Student, chat: Chat) -> SendOut:
    """Ask one question (FR-53, FR-54). A new conversation starts when ``conversation_id`` is
    empty. On 503 ``ai_unavailable`` the question is saved and the conversation stays."""
    try:
        result = await chat.send(str(student.id), body.conversation_id, body.text, str(body.key))
    except ConversationNotFound as err:
        raise _not_found(err) from err
    except ChatUnavailable as err:
        raise ApiError(
            503, "ai_unavailable", "The assistant could not answer. Please try again."
        ) from err
    return SendOut.of(result)


@router.get("/conversations/{conversation_id}", response_model=HistoryOut, responses=ERRORS)
async def get_conversation(conversation_id: str, student: Student, chat: Chat) -> HistoryOut:
    """All messages of one conversation of the student, with their sources."""
    try:
        messages = await chat.history(str(student.id), conversation_id)
    except ConversationNotFound as err:
        raise _not_found(err) from err
    return HistoryOut(
        conversation_id=conversation_id,
        messages=[HistoryMessageOut.of(m) for m in messages],
    )
