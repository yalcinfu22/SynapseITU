"""HTTP API of the chatbot (WBS-10.3, UC-15; Design Spec 4.5.4, 4.5.5; ADR-0004).

The conversation flow has its own tests (test_chatbot_service.py). These tests check the HTTP
layer with a stub service: access, status codes, error codes and the body format.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.chatbot.api import get_chat_service
from app.chatbot.service import (
    ChatResult,
    ChatUnavailable,
    ConversationNotFound,
    Outcome,
    Source,
)
from app.chatbot.store import StoredMessage
from app.main import create_app

SEND = "/chat/messages"
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="student", verified=False)
SUSPENDED = CurrentUser(id=uuid4(), role="student", verified=True, suspended=True)
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)

LAB = Source("lab", "r1", "Robotics Lab", "https://uni.test/r1")
ANSWER = ChatResult(Outcome.OK, "c1", "answer", "en", "Robotics Lab works on robots.", [LAB])


class StubChat:
    def __init__(self, result: ChatResult = ANSWER, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.sent: list[tuple] = []
        self.started: list[str] = []

    async def start(self, student_id) -> str:
        self.started.append(student_id)
        return "c-new"

    async def send(self, student_id, conversation_id, text, key) -> ChatResult:
        self.sent.append((student_id, conversation_id, text, key))
        if self.error:
            raise self.error
        return self.result

    async def history(self, student_id, conversation_id) -> list[StoredMessage]:
        if student_id != str(STUDENT.id) or conversation_id != "c1":
            raise ConversationNotFound(conversation_id)
        return [
            StoredMessage("user", "Which labs work on robotics?"),
            StoredMessage("assistant", "Robotics Lab works on robots.", "answer", [LAB]),
        ]


def client(user: CurrentUser | None, chat: StubChat | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: user
    if chat is not None:
        app.dependency_overrides[get_chat_service] = lambda: chat
    return TestClient(app)


def body(**fields) -> dict:
    return {
        "conversation_id": None,
        "text": "Which labs work on robotics?",
        "key": str(uuid4()),
    } | (fields)


def error_code(response) -> str:
    return response.json()["error"]["code"]


# ---- POST /chat/messages ---------------------------------------------------------------------


def test_a_question_gets_the_answer_with_its_sources():
    chat = StubChat()
    request = body()
    response = client(STUDENT, chat).post(SEND, json=request)
    assert response.status_code == 200
    assert response.json() == {
        "outcome": "ok",
        "conversation_id": "c1",
        "message": {
            "kind": "answer",
            "language": "en",
            "text": "Robotics Lab works on robots.",
            "sources": [
                {
                    "type": "lab",
                    "id": "r1",
                    "title": "Robotics Lab",
                    "source_url": "https://uni.test/r1",
                }
            ],
        },
    }
    assert chat.sent == [(str(STUDENT.id), None, request["text"], request["key"])]


def test_a_follow_up_sends_the_conversation_id():
    chat = StubChat()
    client(STUDENT, chat).post(SEND, json=body(conversation_id="c1"))
    assert chat.sent[0][1] == "c1"


@pytest.mark.parametrize(
    "outcome", [Outcome.SWITCH_OFF, Outcome.LIMIT_REACHED, Outcome.CONVERSATION_FULL]
)
def test_the_alternative_flows_are_answers_without_a_message(outcome):
    chat = StubChat(ChatResult(outcome, "c1" if outcome is Outcome.CONVERSATION_FULL else None))
    response = client(STUDENT, chat).post(SEND, json=body())
    assert response.status_code == 200
    assert response.json()["outcome"] == outcome.value
    assert response.json()["message"] is None


def test_an_ai_failure_is_503_ai_unavailable():
    chat = StubChat(error=ChatUnavailable("c1"))
    response = client(STUDENT, chat).post(SEND, json=body(conversation_id="c1"))
    assert response.status_code == 503
    assert error_code(response) == "ai_unavailable"


def test_the_conversation_of_another_student_is_404():
    chat = StubChat(error=ConversationNotFound("c9"))
    response = client(STUDENT, chat).post(SEND, json=body(conversation_id="c9"))
    assert response.status_code == 404
    assert error_code(response) == "conversation_not_found"


@pytest.mark.parametrize(
    "fields",
    [{"text": ""}, {"text": "   "}, {"text": "x" * 1001}, {"key": "not-a-uuid"}],
)
def test_an_invalid_body_is_422(fields):
    chat = StubChat()
    response = client(STUDENT, chat).post(SEND, json=body(**fields))
    assert response.status_code == 422
    assert error_code(response) == "validation_failed"
    assert chat.sent == []


# ---- access (FR-08, NFR-03) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("user", "status", "code"),
    [
        (None, 401, "not_authenticated"),
        (OWNER, 403, "forbidden"),
        (UNVERIFIED, 403, "not_verified"),
        (SUSPENDED, 403, "account_suspended"),
    ],
)
def test_only_an_active_verified_student_may_chat(user, status, code):
    chat = StubChat()
    response = client(user, chat).post(SEND, json=body())
    assert (response.status_code, error_code(response)) == (status, code)
    assert chat.sent == []


def test_without_the_adapters_the_chat_is_not_configured():
    """The app wires no stand-in data (R3): 503 until the ports have adapters."""
    response = client(STUDENT).post(SEND, json=body())
    assert response.status_code == 503
    assert error_code(response) == "not_configured"


def test_login_is_checked_before_the_configuration():
    response = client(None).post(SEND, json=body())
    assert response.status_code == 401


# ---- POST /chat/conversations (#95 review: a failed first question keeps its conversation) ----


def test_a_student_starts_an_empty_conversation():
    chat = StubChat()
    response = client(STUDENT, chat).post("/chat/conversations")
    assert response.status_code == 201
    assert response.json() == {"conversation_id": "c-new"}
    assert chat.started == [str(STUDENT.id)]
    assert chat.sent == []  # no question and no AI run


def test_only_a_verified_student_starts_a_conversation():
    response = client(OWNER, StubChat()).post("/chat/conversations")
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


# ---- private content (#95 review) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "json"),
    [
        ("post", SEND, body()),
        ("post", "/chat/conversations", None),
        ("get", "/chat/conversations/c1", None),
    ],
)
def test_the_browser_does_not_store_the_conversation(method, path, json):
    send = getattr(client(STUDENT, StubChat()), method)
    response = send(path, json=json) if json else send(path)
    assert response.status_code < 300
    assert response.headers["cache-control"] == "no-store"


# ---- GET /chat/conversations/{id} -------------------------------------------------------------


def test_the_history_has_the_messages_with_their_sources():
    response = client(STUDENT, StubChat()).get("/chat/conversations/c1")
    assert response.status_code == 200
    messages = response.json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["kind"] == "answer"
    assert messages[1]["sources"][0]["id"] == "r1"
    assert messages[0]["kind"] is None and messages[0]["sources"] == []


def test_the_history_of_another_conversation_is_404():
    response = client(STUDENT, StubChat()).get("/chat/conversations/c9")
    assert response.status_code == 404
    assert error_code(response) == "conversation_not_found"


# ---- API document (ADR-0004: only the codes a route really returns) ----------------------------


def test_the_api_document_lists_the_real_error_codes():
    paths = create_app().openapi()["paths"]
    send = set(paths[SEND]["post"]["responses"])
    history = set(paths["/chat/conversations/{conversation_id}"]["get"]["responses"])
    start = set(paths["/chat/conversations"]["post"]["responses"])
    assert send == {"200", "401", "403", "409", "404", "422", "503"}
    assert history == {"200", "401", "403", "409", "404", "422", "503"}
    assert start == {"201", "401", "403", "409", "503"}
