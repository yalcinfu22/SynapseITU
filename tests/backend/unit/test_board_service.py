"""Rules of the Questions & Discussions boards (WBS-9.1: FR-46, FR-47, FR-49, FR-50, FR-27)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.boards.repository import InMemoryBoardRepository
from app.boards.schemas import ReplyCreate, ThreadCreate
from app.boards.service import BoardService
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
ITU = uuid4()


def person(role="student", verified=True, suspended=False):
    return CurrentUser(id=uuid4(), role=role, verified=verified, suspended=suspended)


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        self.now += timedelta(seconds=1)  # every post gets a later time
        return self.now


class RecordingEvents:
    def __init__(self):
        self.posts = []

    async def post_created(self, post):
        self.posts.append(post.id)


@pytest.fixture
def events():
    return RecordingEvents()


@pytest.fixture
def boards(events):
    return BoardService(InMemoryBoardRepository(institutions=[ITU]), events=events, clock=Clock())


@pytest.fixture
def opportunities(boards):
    service = OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), events=boards, clock=lambda: NOW
    )
    boards.opportunities = service
    return service


def question(title="Is the lab open to 2nd-year students?", kind="question"):
    return ThreadCreate(kind=kind, title=title, body="I am in my second year.")


async def raises(code, coro):
    with pytest.raises(ApiError) as exc:
        await coro
    assert exc.value.code == code
    return exc.value


# --- Boards (FR-46, FR-27) ---


async def test_there_is_one_general_board(boards):
    assert (await boards.general_board()).id == (await boards.general_board()).id


async def test_an_institution_has_one_board_and_an_unknown_one_has_none(boards):
    first = await boards.institution_board(ITU)
    assert first.scope == "institution" and first.institution_id == ITU
    assert (await boards.institution_board(ITU)).id == first.id
    await raises("board_not_found", boards.institution_board(uuid4()))


async def test_publishing_an_opportunity_creates_its_board(boards, opportunities):
    owner = person("owner")
    form = OpportunityCreate(
        title="RA", description="Lab.", institution_id=ITU, deadline=NOW + timedelta(days=9)
    )
    draft = await opportunities.create(owner, form)
    await raises("board_not_found", boards.opportunity_board(draft.id))  # a draft has none
    await opportunities.publish(owner, draft.id)
    board = await boards.opportunity_board(draft.id)
    assert board.scope == "opportunity" and board.opportunity_id == draft.id
    # Reopening does not create a second board.
    await opportunities.close(owner, draft.id)
    await opportunities.reopen(owner, draft.id)
    assert (await boards.opportunity_board(draft.id)).id == board.id


# --- Posting (FR-47, FR-50) ---


async def test_a_verified_user_asks_a_question_with_the_role_shown(boards, events):
    board = await boards.general_board()
    student = person("student")
    post = await boards.create_thread(student, board.id, question())
    assert (post.kind, post.question_state, post.author_id) == ("question", "open", student.id)
    assert post.author_role == "student"
    assert events.posts == [post.id]


async def test_a_discussion_has_no_question_state(boards):
    board = await boards.general_board()
    post = await boards.create_thread(person(), board.id, question(kind="discussion"))
    assert post.question_state is None


@pytest.mark.parametrize(
    ("who", "code"),
    [(person(verified=False), "not_verified"), (person(suspended=True), "account_suspended")],
)
async def test_only_verified_active_users_post(boards, who, code):
    board = await boards.general_board()
    err = await raises(code, boards.create_thread(who, board.id, question()))
    assert err.status == 403
    thread = await boards.create_thread(person(), board.id, question())
    await raises(code, boards.reply(who, thread.id, ReplyCreate(body="Me too.")))


async def test_posting_to_an_unknown_board_is_not_found(boards):
    await raises("board_not_found", boards.create_thread(person(), uuid4(), question()))


async def test_replies_go_to_a_thread_not_to_a_reply(boards):
    board = await boards.general_board()
    thread = await boards.create_thread(person(), board.id, question())
    reply = await boards.reply(person("owner"), thread.id, ReplyCreate(body="Yes."))
    assert (reply.kind, reply.parent_id, reply.board_id, reply.title) == (
        "reply",
        thread.id,
        board.id,
        None,
    )
    err = await raises("invalid_parent", boards.reply(person(), reply.id, ReplyCreate(body="x")))
    assert err.status == 409
    await raises("post_not_found", boards.reply(person(), uuid4(), ReplyCreate(body="x")))


# --- Reading (FR-46, FR-49) ---


async def test_tabs_list_their_own_threads_newest_first_with_reply_counts(boards):
    board = await boards.general_board()
    older = await boards.create_thread(person(), board.id, question("Older"))
    newer = await boards.create_thread(person(), board.id, question("Newer"))
    await boards.create_thread(person(), board.id, question("A discussion", kind="discussion"))
    await boards.reply(person(), older.id, ReplyCreate(body="An answer."))
    listed = await boards.list_threads(board.id, "question")
    assert [(s.thread.id, s.reply_count) for s in listed] == [(newer.id, 0), (older.id, 1)]
    assert [s.thread.title for s in await boards.list_threads(board.id, "discussion")] == [
        "A discussion"
    ]
    assert [
        s.thread.id for s in await boards.list_threads(board.id, "question", limit=1, offset=1)
    ] == [older.id]


async def test_a_thread_opens_from_its_question_or_from_any_reply(boards):
    board = await boards.general_board()
    thread = await boards.create_thread(person(), board.id, question())
    first = await boards.reply(person(), thread.id, ReplyCreate(body="First."))
    second = await boards.reply(person(), thread.id, ReplyCreate(body="Second."))
    for post_id in (thread.id, second.id):
        opened = await boards.get_thread(post_id)
        assert opened.thread.id == thread.id
        assert [r.id for r in opened.replies] == [first.id, second.id]  # oldest first


async def test_hidden_posts_are_not_shown(boards):
    board = await boards.general_board()
    thread = await boards.create_thread(person(), board.id, question())
    reply = await boards.reply(person(), thread.id, ReplyCreate(body="Spam."))
    stored = boards.repository._posts  # moderation (WBS-2.2) will set this
    stored[reply.id].visibility = "hidden"
    assert (await boards.get_thread(thread.id)).replies == []
    stored[thread.id].visibility = "removed"
    await raises("post_not_found", boards.get_thread(thread.id))
    assert await boards.list_threads(board.id, "question") == []


async def test_replies_by_the_opportunity_owner_are_marked(boards, opportunities):
    owner = person("owner")
    form = OpportunityCreate(
        title="RA",
        description="Lab.",
        institution_id=ITU,
        deadline=NOW + timedelta(days=9),
        publish=True,
    )
    opportunity = await opportunities.create(owner, form)
    board = await boards.opportunity_board(opportunity.id)
    thread = await boards.create_thread(person(), board.id, question())
    by_owner = await boards.reply(owner, thread.id, ReplyCreate(body="Yes, it is."))
    by_student = await boards.reply(person(), thread.id, ReplyCreate(body="I think so."))
    opened = await boards.get_thread(thread.id)
    assert opened.owner_answer_ids == {by_owner.id}
    assert by_student.id not in opened.owner_answer_ids


async def test_on_the_general_board_no_reply_is_an_owner_answer(boards, opportunities):
    board = await boards.general_board()
    thread = await boards.create_thread(person(), board.id, question())
    await boards.reply(person("owner"), thread.id, ReplyCreate(body="Hi."))
    assert (await boards.get_thread(thread.id)).owner_answer_ids == set()


async def test_a_new_reply_knows_whether_it_is_the_owners_answer(boards, opportunities):
    """The same rule as the thread view (review of #70)."""
    owner = person("owner")
    form = OpportunityCreate(
        title="RA",
        description="Lab.",
        institution_id=ITU,
        deadline=NOW + timedelta(days=9),
        publish=True,
    )
    opportunity = await opportunities.create(owner, form)
    board = await boards.opportunity_board(opportunity.id)
    thread = await boards.create_thread(person(), board.id, question())
    assert not await boards.is_owner_answer(thread)  # a thread is never an answer
    by_owner = await boards.reply(owner, thread.id, ReplyCreate(body="Yes."))
    by_student = await boards.reply(person(), thread.id, ReplyCreate(body="Maybe."))
    assert await boards.is_owner_answer(by_owner)
    assert not await boards.is_owner_answer(by_student)
    general = await boards.general_board()
    elsewhere = await boards.create_thread(person(), general.id, question())
    assert not await boards.is_owner_answer(
        await boards.reply(owner, elsewhere.id, ReplyCreate(body="Hi."))
    )
