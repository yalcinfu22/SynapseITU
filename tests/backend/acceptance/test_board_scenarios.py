"""Acceptance scenarios of the Requirements Specification (Appendix A) for WBS-9.1, part 1.

The Gherkin runner (WBS-15.1) is not in the repository yet, so each scenario is a plain test
with its Given / When / Then steps. Votes, best answers, member labels and reports (US-40 to
US-43) come with the next part of WBS-9.1.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.boards.repository import InMemoryBoardRepository
from app.boards.schemas import ThreadCreate
from app.boards.service import BoardService
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()


@pytest.fixture
def boards():
    return BoardService(InMemoryBoardRepository(institutions=[ITU]), clock=lambda: NOW)


async def test_us38_a_visitor_reads_a_board_without_an_account(boards):
    # Given a board with a question
    board = await boards.general_board()
    author = CurrentUser(id=uuid4(), role="student", verified=True)
    asked = await boards.create_thread(
        author, board.id, ThreadCreate(kind="question", title="Deadline?", body="When?")
    )
    # When a visitor opens the board (no user is passed: reading needs no account)
    listed = await boards.list_threads(board.id, "question")
    # Then the question is shown
    assert [s.thread.id for s in listed] == [asked.id]


async def test_us39_only_a_verified_user_posts_a_question(boards):
    board = await boards.general_board()
    form = ThreadCreate(kind="question", title="Deadline?", body="When?")
    # Given an unverified user
    unverified = CurrentUser(id=uuid4(), role="student", verified=False)
    # When the user posts a question
    with pytest.raises(ApiError) as exc:
        await boards.create_thread(unverified, board.id, form)
    # Then the system asks them to verify, and nothing is posted
    assert exc.value.code == "not_verified"
    assert await boards.list_threads(board.id, "question") == []
    # And a verified user's question is published without an AI check
    verified = CurrentUser(id=uuid4(), role="student", verified=True)
    post = await boards.create_thread(verified, board.id, form)
    assert post.visibility == "visible"


async def test_sc_fr27_publishing_creates_the_opportunitys_board(boards):
    """SC-FR-27, now fully verifiable (N-06): WBS-9.1 creates the board."""
    opportunities = OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), events=boards, clock=lambda: NOW
    )
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    # Given a verified Owner with a valid opportunity
    form = OpportunityCreate(
        title="RA", description="Lab.", institution_id=ITU, deadline=NOW + timedelta(days=9)
    )
    draft = await opportunities.create(owner, form)
    # When the Owner publishes it
    published = await opportunities.publish(owner, draft.id)
    # Then the opportunity is open
    assert published.status == "open"
    # And one Questions & Discussions board linked to it is created
    board = await boards.opportunity_board(draft.id)
    assert board.opportunity_id == draft.id
