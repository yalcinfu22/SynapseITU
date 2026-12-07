"""Acceptance scenarios of the Requirements Specification (Appendix A) for WBS-9.1, part 2:
US-40 to US-43. Plain tests with Given / When / Then steps (no Gherkin runner yet, WBS-15.1)."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.boards.models import Membership
from app.boards.repository import InMemoryBoardRepository
from app.boards.schemas import AnswerAccept, ReplyCreate, ReportCreate, ThreadCreate, VoteCreate
from app.boards.service import BoardService
from app.errors import ApiError

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()


def verified():
    return CurrentUser(id=uuid4(), role="student", verified=True)


@pytest.fixture
def boards():
    return BoardService(InMemoryBoardRepository(institutions=[ITU]), clock=lambda: NOW)


async def question_with_reply(boards, asker, board=None):
    board = board or await boards.general_board()
    question = await boards.create_thread(
        asker, board.id, ThreadCreate(kind="question", title="Deadline?", body="When is it?")
    )
    answerer = verified()
    reply = await boards.reply(answerer, question.id, ReplyCreate(body="On 1 March."))
    return question, reply, answerer


async def test_us40_one_vote_per_user_and_none_on_ones_own_post(boards):
    question, reply, answerer = await question_with_reply(boards, verified())
    voter = verified()
    # Given a verified user who upvoted a reply
    await boards.vote(voter, reply.id, VoteCreate(value=1))
    # When the user votes again with the other value
    result = await boards.vote(voter, reply.id, VoteCreate(value=-1))
    # Then the first vote is changed, not added
    assert (result.score, result.my_vote) == (-1, -1)
    # And the author cannot vote on their own reply
    with pytest.raises(ApiError) as exc:
        await boards.vote(answerer, reply.id, VoteCreate(value=1))
    assert exc.value.code == "self_vote"


async def test_us41_only_the_asker_marks_the_best_answer(boards):
    asker = verified()
    question, reply, _ = await question_with_reply(boards, asker)
    # Given a question with a reply, when someone else tries to mark the best answer
    with pytest.raises(ApiError) as exc:
        await boards.accept_answer(verified(), question.id, AnswerAccept(answer_id=reply.id))
    # Then it is refused
    assert exc.value.code == "not_asker"
    # When the asker marks it, then the reply is the best answer
    await boards.accept_answer(asker, question.id, AnswerAccept(answer_id=reply.id))
    assert (await boards.get_thread(question.id)).accepted_answer_id == reply.id


async def test_us42_a_user_reports_a_post_for_the_admin_queue(boards):
    question, _, _ = await question_with_reply(boards, verified())
    reporter = verified()
    # Given a post, when a verified user reports it with a reason
    report = await boards.report(reporter, question.id, ReportCreate(reason="Spam"))
    # Then an open report reaches the admin queue
    assert report.status == "open" and report.reason == "Spam"
    assert boards.repository.reports[0].post_id == question.id
    # And reporting it again shows a message instead of a second report
    with pytest.raises(ApiError) as exc:
        await boards.report(reporter, question.id, ReportCreate(reason="Spam"))
    assert exc.value.code == "already_reported"


async def test_us43_the_member_label_appears_only_for_recorded_members(boards):
    board = await boards.institution_board(ITU)
    member = verified()
    await boards.repository.add_membership(
        Membership(uuid4(), member.id, ITU, None, start_date=date(2025, 9, 1))
    )
    # Given a question by a recorded member and a reply by someone who is not one
    question, reply, answerer = await question_with_reply(boards, member, board)
    # When anyone reads the thread
    thread = await boards.get_thread(question.id)
    # Then only the member's post carries the label, and every post shows the author's role
    assert thread.member_labels == {member.id: "current_member"}
    assert answerer.id not in thread.member_labels
    assert {thread.thread.author_role, reply.author_role} == {"student"}
