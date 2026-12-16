"""Votes, best answers, member labels and reports (WBS-9.1 part 2: FR-48 to FR-51)."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.boards.models import Membership
from app.boards.repository import InMemoryBoardRepository
from app.boards.schemas import AnswerAccept, ReplyCreate, ReportCreate, ThreadCreate, VoteCreate
from app.boards.service import BoardService
from app.errors import ApiError

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
TODAY = NOW.date()
ITU = uuid4()


def person(role="student", verified=True, suspended=False):
    return CurrentUser(id=uuid4(), role=role, verified=verified, suspended=suspended)


class Recorder:
    def __init__(self):
        self.calls = []

    async def post_created(self, post):
        self.calls.append(("post_created", post.id))

    async def vote_changed(self, post, voter_id, previous, current):
        self.calls.append(("vote_changed", post.id, previous, current))

    async def answer_accepted(self, question, answer):
        self.calls.append(("answer_accepted", question.id, answer.id))

    async def report_created(self, report):
        self.calls.append(("report_created", report.post_id))


@pytest.fixture
def events():
    return Recorder()


@pytest.fixture
def boards(events):
    return BoardService(
        InMemoryBoardRepository(institutions=[ITU]), events=events, clock=lambda: NOW
    )


async def ask(boards, asker, kind="question", board=None):
    board = board or await boards.general_board()
    return await boards.create_thread(
        asker, board.id, ThreadCreate(kind=kind, title="Paper needed?", body="Is one required?")
    )


async def raises(code, coro):
    with pytest.raises(ApiError) as exc:
        await coro
    assert exc.value.code == code
    return exc.value


# --- Votes (FR-48) ---


async def test_a_vote_counts_once_and_a_second_vote_changes_or_withdraws_it(boards, events):
    post = await ask(boards, person())
    voter = person()
    up = VoteCreate(value=1)
    assert (await boards.vote(voter, post.id, up)).score == 1
    assert (await boards.vote(person(), post.id, up)).score == 2  # another voter
    changed = await boards.vote(voter, post.id, VoteCreate(value=-1))
    assert (changed.score, changed.my_vote) == (0, -1)
    withdrawn = await boards.vote(voter, post.id, VoteCreate(value=-1))  # same value again
    assert (withdrawn.score, withdrawn.my_vote) == (1, None)
    assert [c[2:] for c in events.calls if c[0] == "vote_changed"][:3] == [
        (None, 1),
        (None, 1),
        (1, -1),
    ]


async def test_no_vote_on_ones_own_post(boards):
    author = person()
    post = await ask(boards, author)
    err = await raises("self_vote", boards.vote(author, post.id, VoteCreate(value=1)))
    assert err.status == 403


async def test_only_verified_users_vote(boards):
    post = await ask(boards, person())
    await raises("not_verified", boards.vote(person(verified=False), post.id, VoteCreate(value=1)))


async def test_the_thread_shows_scores_and_the_readers_own_vote(boards):
    thread = await ask(boards, person())
    reply = await boards.reply(person(), thread.id, ReplyCreate(body="Yes."))
    reader = person()
    await boards.vote(reader, reply.id, VoteCreate(value=1))
    await boards.vote(person(), thread.id, VoteCreate(value=-1))
    opened = await boards.get_thread(thread.id, reader)
    assert opened.scores == {thread.id: -1, reply.id: 1}
    assert opened.my_votes == {reply.id: 1}
    assert (await boards.get_thread(thread.id)).my_votes == {}  # a visitor has no votes
    summary = (await boards.list_threads(thread.board_id, "question"))[0]
    assert summary.score == -1


# --- Best answer (FR-49) ---


async def test_only_the_asker_accepts_one_reply_by_someone_else_once(boards, events):
    asker = person()
    question = await ask(boards, asker)
    answer = await boards.reply(person(), question.id, ReplyCreate(body="No paper needed."))
    other = await boards.reply(person(), question.id, ReplyCreate(body="Maybe."))
    await raises(
        "not_asker", boards.accept_answer(person(), question.id, AnswerAccept(answer_id=answer.id))
    )
    await boards.accept_answer(asker, question.id, AnswerAccept(answer_id=answer.id))
    assert ("answer_accepted", question.id, answer.id) in events.calls
    assert (await boards.get_thread(question.id)).accepted_answer_id == answer.id
    err = await raises(
        "answer_already_accepted",
        boards.accept_answer(asker, question.id, AnswerAccept(answer_id=other.id)),
    )
    assert err.status == 409


async def test_the_best_answer_must_be_another_persons_reply_to_this_question(boards):
    asker = person()
    question = await ask(boards, asker)
    own = await boards.reply(asker, question.id, ReplyCreate(body="Update: found it."))
    await raises(
        "own_answer", boards.accept_answer(asker, question.id, AnswerAccept(answer_id=own.id))
    )
    elsewhere = await ask(boards, person())
    foreign = await boards.reply(person(), elsewhere.id, ReplyCreate(body="Elsewhere."))
    await raises(
        "not_an_answer",
        boards.accept_answer(asker, question.id, AnswerAccept(answer_id=foreign.id)),
    )
    await raises(
        "post_not_found", boards.accept_answer(asker, question.id, AnswerAccept(answer_id=uuid4()))
    )


async def test_a_discussion_has_no_best_answer(boards):
    author = person()
    discussion = await ask(boards, author, kind="discussion")
    reply = await boards.reply(person(), discussion.id, ReplyCreate(body="Agreed."))
    await raises(
        "not_a_question",
        boards.accept_answer(author, discussion.id, AnswerAccept(answer_id=reply.id)),
    )


# --- Member labels (FR-50) ---


async def test_labels_only_for_recorded_members_of_the_boards_institution(boards):
    board = await boards.institution_board(ITU)
    current, former, future, other = person(), person(), person(), person()
    for user, start, end in [
        (current, TODAY - timedelta(days=300), None),
        (former, date(2024, 1, 1), date(2025, 6, 30)),
        (future, TODAY + timedelta(days=30), None),  # not a member yet
    ]:
        await boards.repository.add_membership(
            Membership(uuid4(), user.id, ITU, None, start_date=start, end_date=end)
        )
    await boards.repository.add_membership(  # a member elsewhere
        Membership(uuid4(), other.id, uuid4(), None, start_date=date(2024, 1, 1))
    )
    thread = await ask(boards, current, board=board)
    for user in (former, future, other):
        await boards.reply(user, thread.id, ReplyCreate(body="Hello."))
    labels = (await boards.get_thread(thread.id)).member_labels
    assert labels == {current.id: "current_member", former.id: "former_member"}


async def test_the_general_board_shows_no_member_labels(boards):
    member = person()
    await boards.repository.add_membership(
        Membership(uuid4(), member.id, ITU, None, start_date=date(2024, 1, 1))
    )
    thread = await ask(boards, member)
    assert (await boards.get_thread(thread.id)).member_labels == {}


# --- Reports (FR-51) ---


async def test_a_verified_user_reports_a_post_once(boards, events):
    post = await ask(boards, person())
    reporter = person()
    report = await boards.report(reporter, post.id, ReportCreate(reason="Spam"))
    assert (report.status, report.post_id, report.reporter_id) == ("open", post.id, reporter.id)
    assert ("report_created", post.id) in events.calls
    err = await raises(
        "already_reported", boards.report(reporter, post.id, ReportCreate(reason="x"))
    )
    assert err.status == 409
    await boards.report(person(), post.id, ReportCreate(reason="Spam"))  # another reporter
    assert len(boards.repository.reports) == 2


async def test_unverified_users_and_visitors_cannot_report(boards):
    post = await ask(boards, person())
    await raises(
        "not_verified", boards.report(person(verified=False), post.id, ReportCreate(reason="x"))
    )
    await raises("post_not_found", boards.report(person(), uuid4(), ReportCreate(reason="x")))


async def test_the_thread_list_shows_member_labels(boards):
    """Review of #71: the list shows the same member label as the thread view."""
    board = await boards.institution_board(ITU)
    member, outsider = person(), person()
    await boards.repository.add_membership(
        Membership(uuid4(), member.id, ITU, None, start_date=date(2025, 1, 1))
    )
    await ask(boards, member, board=board)
    await ask(boards, outsider, board=board)
    listed = await boards.list_threads(board.id, "question", viewer=outsider)
    assert {s.thread.author_id: s.member_label for s in listed} == {
        member.id: "current_member",
        outsider.id: None,
    }


# --- Effective visibility and accepting an answer (review of #71) ---


@pytest.mark.parametrize("thread_visibility", ["hidden", "removed"])
async def test_a_visible_reply_under_a_hidden_thread_cannot_be_voted_on_or_reported(
    boards, events, thread_visibility
):
    asker, answerer, reader = person(), person(), person()
    thread = await ask(boards, asker)
    reply = await boards.reply(answerer, thread.id, ReplyCreate(body="Yes, one paper."))
    boards.repository._posts[thread.id].visibility = thread_visibility  # moderation (FR-11)
    await raises("post_not_found", boards.vote(reader, reply.id, VoteCreate(value=1)))
    await raises(
        "post_not_found", boards.report(reader, reply.id, ReportCreate(reason="Off topic"))
    )
    await raises("post_not_found", boards.get_thread(reply.id))  # as the board shows it
    assert ("vote_changed", reply.id, None, 1) not in events.calls  # no reward could follow


async def test_a_hidden_reply_under_a_visible_thread_cannot_be_voted_on(boards):
    thread = await ask(boards, person())
    reply = await boards.reply(person(), thread.id, ReplyCreate(body="Spam."))
    boards.repository._posts[reply.id].visibility = "hidden"
    await raises("post_not_found", boards.vote(person(), reply.id, VoteCreate(value=1)))
    assert (await boards.vote(person(), thread.id, VoteCreate(value=1))).score == 1


async def test_an_answer_whose_author_deleted_their_account_cannot_be_accepted(boards, events):
    """FR-09 keeps the reply, anonymous; FR-56/57 need someone to receive the reward."""
    asker = person()
    question = await ask(boards, asker)
    answer = await boards.reply(person(), question.id, ReplyCreate(body="One paper."))
    boards.repository._posts[answer.id].author_id = None  # the account was deleted
    await raises(
        "answer_author_deleted",
        boards.accept_answer(asker, question.id, AnswerAccept(answer_id=answer.id)),
    )
    assert not any(c[0] == "answer_accepted" for c in events.calls)
    other = await boards.reply(person(), question.id, ReplyCreate(body="Two papers."))
    await boards.accept_answer(asker, question.id, AnswerAccept(answer_id=other.id))
