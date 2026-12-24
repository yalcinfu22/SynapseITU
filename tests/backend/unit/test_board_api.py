"""HTTP behaviour of the board endpoints (WBS-9.1, ADR-0004)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.boards.repository import InMemoryBoardRepository
from app.boards.service import BoardService
from app.main import create_app
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService

ITU = uuid4()
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="student", verified=False)


class Session:
    def __init__(self, configured=True):
        boards = opportunities = None
        if configured:
            boards = BoardService(InMemoryBoardRepository(institutions=[ITU]))
            opportunities = OpportunityService(
                InMemoryOpportunityRepository(institutions=[ITU]), events=boards
            )
            boards.opportunities = opportunities
        self.app = create_app(opportunity_service=opportunities, board_service=boards)
        self.user = None
        self.app.dependency_overrides[authenticate] = lambda: self.user
        self.client = TestClient(self.app)

    def as_(self, user):
        self.user = user
        return self.client


@pytest.fixture
def s():
    return Session()


def general(s):
    return s.as_(None).get("/boards/general").json()["id"]


def ask(s, board_id, user=STUDENT, **overrides):
    body = {"kind": "question", "title": "Open to 2nd-years?", "body": "I am in year 2."}
    resp = s.as_(user).post(f"/boards/{board_id}/threads", json={**body, **overrides})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_anyone_reads_the_boards_without_an_account(s):
    board_id = general(s)
    thread = ask(s, board_id)
    listed = s.as_(None).get(f"/boards/{board_id}/threads", params={"kind": "question"})
    assert listed.status_code == 200
    assert listed.json()["items"][0]["thread"]["id"] == thread["id"]
    assert s.as_(None).get(f"/posts/{thread['id']}").status_code == 200


def test_a_question_shows_the_author_role(s):
    thread = ask(s, general(s))
    assert thread["author_role"] == "student"
    assert thread["question_state"] == "open"
    assert thread["owner_answer"] is False


def test_a_visitor_is_asked_to_log_in_and_an_unverified_user_to_verify(s):
    board_id = general(s)
    body = {"kind": "question", "title": "t", "body": "b"}
    visitor = s.as_(None).post(f"/boards/{board_id}/threads", json=body)
    assert visitor.status_code == 401
    assert visitor.json()["error"]["code"] == "not_authenticated"
    unverified = s.as_(UNVERIFIED).post(f"/boards/{board_id}/threads", json=body)
    assert unverified.status_code == 403
    assert unverified.json()["error"]["code"] == "not_verified"


def test_reply_and_open_the_thread(s):
    thread = ask(s, general(s))
    reply = s.as_(STUDENT).post(f"/posts/{thread['id']}/replies", json={"body": "Yes."})
    assert reply.status_code == 201
    opened = s.as_(None).get(f"/posts/{reply.json()['id']}").json()
    assert opened["thread"]["id"] == thread["id"]
    assert [r["body"] for r in opened["replies"]] == ["Yes."]


def test_a_reply_to_a_reply_is_a_conflict(s):
    thread = ask(s, general(s))
    reply = s.as_(STUDENT).post(f"/posts/{thread['id']}/replies", json={"body": "Yes."}).json()
    resp = s.as_(STUDENT).post(f"/posts/{reply['id']}/replies", json={"body": "No."})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_parent"


def test_validation_errors_name_each_field(s):
    board_id = general(s)
    resp = s.as_(STUDENT).post(
        f"/boards/{board_id}/threads", json={"kind": "reply", "title": " ", "body": ""}
    )
    assert resp.status_code == 422
    assert {f["field"] for f in resp.json()["error"]["fields"]} == {"kind", "title", "body"}


def test_the_tab_is_required(s):
    resp = s.as_(None).get(f"/boards/{general(s)}/threads")
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"][0]["field"] == "kind"


def test_unknown_boards_and_posts_are_not_found(s):
    assert s.as_(None).get(f"/boards/institutions/{uuid4()}").json()["error"]["code"] == (
        "board_not_found"
    )
    assert s.as_(None).get(f"/boards/opportunities/{uuid4()}").status_code == 404
    assert s.as_(None).get(f"/posts/{uuid4()}").json()["error"]["code"] == "post_not_found"


def test_an_opportunity_board_marks_the_owner_answer(s):
    deadline = (datetime.now(UTC) + timedelta(days=9)).isoformat()
    created = s.as_(OWNER).post(
        "/opportunities",
        json={
            "title": "RA",
            "description": "Lab.",
            "institution_id": str(ITU),
            "deadline": deadline,
            "publish": True,
        },
    )
    assert created.status_code == 201, created.text
    board = s.as_(None).get(f"/boards/opportunities/{created.json()['id']}").json()
    thread = ask(s, board["id"])
    reply = s.as_(OWNER).post(f"/posts/{thread['id']}/replies", json={"body": "Yes, it is."})
    assert reply.status_code == 201
    assert reply.json()["owner_answer"] is True  # the reply's own response (review of #70)
    by_student = s.as_(STUDENT).post(f"/posts/{thread['id']}/replies", json={"body": "Me too."})
    assert by_student.json()["owner_answer"] is False
    opened = s.as_(None).get(f"/posts/{thread['id']}").json()
    assert [r["owner_answer"] for r in opened["replies"]] == [True, False]


def test_without_storage_the_boards_answer_503():
    s = Session(configured=False)
    resp = s.as_(None).get("/boards/general")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "not_configured"


@pytest.mark.parametrize(
    ("method", "path", "errors"),
    [
        ("get", "/boards/general", {"503"}),
        ("get", "/boards/institutions/{institution_id}", {"404", "422", "503"}),
        ("get", "/boards/opportunities/{opportunity_id}", {"404", "422", "503"}),
        ("get", "/boards/{board_id}/threads", {"404", "422", "503"}),
        ("post", "/boards/{board_id}/threads", {"401", "403", "404", "422", "503"}),
        ("get", "/posts/{post_id}", {"404", "422", "503"}),
        ("post", "/posts/{post_id}/replies", {"401", "403", "404", "409", "422", "503"}),
        ("post", "/posts/{post_id}/votes", {"401", "403", "404", "409", "422", "503"}),
        ("post", "/posts/{post_id}/accepted-answer", {"401", "403", "404", "409", "422", "503"}),
        ("post", "/posts/{post_id}/reports", {"401", "403", "404", "409", "422", "503"}),
    ],
)
def test_each_route_documents_only_the_errors_it_returns(s, method, path, errors):
    responses = s.client.get("/openapi.json").json()["paths"][path][method]["responses"]
    assert {code for code in responses if code[0] in "45"} == errors


# --- Votes, best answers and reports (part 2) ---

OTHER = CurrentUser(id=uuid4(), role="student", verified=True)


def answered(s):
    thread = ask(s, general(s))
    reply = s.as_(OTHER).post(f"/posts/{thread['id']}/replies", json={"body": "Yes."}).json()
    return thread, reply


def test_vote_change_and_withdraw(s):
    thread, reply = answered(s)
    first = s.as_(STUDENT).post(f"/posts/{reply['id']}/votes", json={"value": 1})
    assert first.status_code == 200
    assert first.json() == {"post_id": reply["id"], "score": 1, "my_vote": 1}
    again = s.as_(STUDENT).post(f"/posts/{reply['id']}/votes", json={"value": 1}).json()
    assert (again["score"], again["my_vote"]) == (0, None)


def test_a_vote_must_be_plus_or_minus_one(s):
    _, reply = answered(s)
    resp = s.as_(STUDENT).post(f"/posts/{reply['id']}/votes", json={"value": 2})
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"][0]["field"] == "value"


def test_voting_on_ones_own_post_is_403(s):
    _, reply = answered(s)
    resp = s.as_(OTHER).post(f"/posts/{reply['id']}/votes", json={"value": 1})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "self_vote"


def test_the_thread_shows_votes_and_the_accepted_answer(s):
    thread, reply = answered(s)
    s.as_(STUDENT).post(f"/posts/{reply['id']}/votes", json={"value": 1})
    accepted = s.as_(STUDENT).post(
        f"/posts/{thread['id']}/accepted-answer", json={"answer_id": reply["id"]}
    )
    assert accepted.status_code == 200
    assert accepted.json() == {"question_id": thread["id"], "answer_id": reply["id"]}
    as_reader = s.as_(STUDENT).get(f"/posts/{thread['id']}").json()["replies"][0]
    assert (as_reader["score"], as_reader["my_vote"], as_reader["accepted"]) == (1, 1, True)
    as_visitor = s.as_(None).get(f"/posts/{thread['id']}").json()["replies"][0]
    assert as_visitor["my_vote"] is None
    listed = s.as_(None).get(f"/boards/{thread['board_id']}/threads", params={"kind": "question"})
    assert listed.json()["items"][0]["thread"]["score"] == 0


def test_only_the_asker_accepts(s):
    thread, reply = answered(s)
    resp = s.as_(OTHER).post(
        f"/posts/{thread['id']}/accepted-answer", json={"answer_id": reply["id"]}
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "not_asker"


def test_report_once(s):
    thread, _ = answered(s)
    first = s.as_(OTHER).post(f"/posts/{thread['id']}/reports", json={"reason": "Spam"})
    assert first.status_code == 201
    assert (first.json()["status"], first.json()["post_id"]) == ("open", thread["id"])
    second = s.as_(OTHER).post(f"/posts/{thread['id']}/reports", json={"reason": "Spam"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_reported"
    visitor = s.as_(None).post(f"/posts/{thread['id']}/reports", json={"reason": "Spam"})
    assert visitor.status_code == 401


def test_the_thread_list_shows_the_readers_own_vote(s):
    """Review of #71 (Ahmet Yusuf): the list and the thread view show the same vote."""
    thread, _ = answered(s)
    s.as_(OTHER).post(f"/posts/{thread['id']}/votes", json={"value": 1})
    as_voter = (
        s.as_(OTHER)
        .get(f"/boards/{thread['board_id']}/threads", params={"kind": "question"})
        .json()["items"][0]["thread"]
    )
    assert (as_voter["score"], as_voter["my_vote"]) == (1, 1)
    as_visitor = (
        s.as_(None)
        .get(f"/boards/{thread['board_id']}/threads", params={"kind": "question"})
        .json()["items"][0]["thread"]
    )
    assert (as_visitor["score"], as_visitor["my_vote"]) == (1, None)
