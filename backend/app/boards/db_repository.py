"""PostgreSQL storage of boards and posts (ADR-0003; tables of migration 003)."""

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    MetaData,
    SmallInteger,
    Table,
    Text,
    and_,
    case,
    delete,
    exists,
    func,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.boards.models import (
    Board,
    MemberLabel,
    Membership,
    Post,
    Report,
    ThreadKind,
    ThreadSummary,
)
from app.db import Database

metadata = MetaData()

institutions = Table("institutions", metadata, Column("id", PgUUID(as_uuid=True), primary_key=True))

group_boards = Table(
    "group_boards",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("scope", Text, nullable=False),
    Column("institution_id", PgUUID(as_uuid=True)),
    Column("opportunity_id", PgUUID(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

posts = Table(
    "posts",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("board_id", PgUUID(as_uuid=True), nullable=False),
    Column("author_id", PgUUID(as_uuid=True)),
    Column("author_role", Text, nullable=False),
    Column("parent_id", PgUUID(as_uuid=True)),
    Column("kind", Text, nullable=False),
    Column("question_state", Text),
    Column("title", Text),
    Column("body", Text, nullable=False),
    Column("visibility", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

post_votes = Table(
    "post_votes",
    metadata,
    Column("post_id", PgUUID(as_uuid=True), primary_key=True),
    Column("voter_id", PgUUID(as_uuid=True), primary_key=True),
    Column("value", SmallInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

accepted_answers = Table(
    "accepted_answers",
    metadata,
    Column("question_id", PgUUID(as_uuid=True), primary_key=True),
    Column("answer_id", PgUUID(as_uuid=True), nullable=False),
    Column("accepted_at", DateTime(timezone=True), nullable=False),
)

memberships = Table(
    "memberships",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("user_id", PgUUID(as_uuid=True), nullable=False),
    Column("institution_id", PgUUID(as_uuid=True)),
    Column("opportunity_id", PgUUID(as_uuid=True)),
    Column("start_date", Date, nullable=False),
    Column("end_date", Date),
)

reports = Table(
    "reports",
    metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    Column("reporter_id", PgUUID(as_uuid=True)),
    Column("post_id", PgUUID(as_uuid=True)),
    Column("target_user_id", PgUUID(as_uuid=True)),
    Column("reason", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("resolved_at", DateTime(timezone=True)),
)

# Read-only views of the existing ledger tables (migration 009).
credit_accounts = Table(
    "credit_accounts",
    metadata,
    Column("key", Text, primary_key=True),
    Column("balance", BigInteger, nullable=False),
)
credit_question_boosts = Table(
    "credit_question_boosts",
    metadata,
    Column("question_id", PgUUID(as_uuid=True), primary_key=True),
    Column("escrow_key", Text, nullable=False),
    Column("closed", Boolean, nullable=False),
)

_POST_FIELDS = (
    "board_id",
    "author_id",
    "author_role",
    "parent_id",
    "kind",
    "question_state",
    "title",
    "body",
    "visibility",
    "created_at",
    "updated_at",
)


class SqlBoardRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._database.transaction()

    # --- Boards ---

    async def add_board_if_missing(self, board: Board) -> Board:
        # The partial unique indexes of migration 003 allow one board per scope target, so
        # two requests at the same time cannot create two boards.
        await self._database.session().execute(
            pg_insert(group_boards)
            .values(
                id=board.id,
                scope=board.scope,
                institution_id=board.institution_id,
                opportunity_id=board.opportunity_id,
                created_at=board.created_at,
            )
            .on_conflict_do_nothing()
        )
        found = await self.find_board(
            institution_id=board.institution_id, opportunity_id=board.opportunity_id
        )
        assert found is not None  # inserted now or by another request before
        return found

    async def get_board(self, board_id: UUID) -> Board | None:
        return await self._board(group_boards.c.id == board_id)

    async def find_board(
        self, *, institution_id: UUID | None = None, opportunity_id: UUID | None = None
    ) -> Board | None:
        if opportunity_id is not None:
            condition = and_(
                group_boards.c.scope == "opportunity",
                group_boards.c.opportunity_id == opportunity_id,
            )
        elif institution_id is not None:
            condition = and_(
                group_boards.c.scope == "institution",
                group_boards.c.institution_id == institution_id,
            )
        else:
            condition = group_boards.c.scope == "general"
        return await self._board(condition)

    async def _board(self, condition: Any) -> Board | None:
        row = (
            (await self._database.session().execute(select(group_boards).where(condition)))
            .mappings()
            .first()
        )
        return Board(**row) if row else None

    async def institution_exists(self, institution_id: UUID) -> bool:
        query = select(exists().where(institutions.c.id == institution_id))
        return bool(await self._database.session().scalar(query))

    # --- Posts ---

    async def add_post(self, post: Post) -> None:
        values = {name: getattr(post, name) for name in _POST_FIELDS}
        await self._database.session().execute(insert(posts).values(id=post.id, **values))

    async def get_post(self, post_id: UUID, *, for_update: bool = False) -> Post | None:
        query = select(posts).where(posts.c.id == post_id)
        if for_update:
            query = query.with_for_update()
        row = (await self._database.session().execute(query)).mappings().first()
        return Post(**row) if row else None

    async def close_question(self, question_id: UUID, at: datetime) -> None:
        await self._database.session().execute(
            update(posts)
            .where(posts.c.id == question_id, posts.c.kind == "question")
            .values(question_state="closed", updated_at=at)
        )

    async def upvotes(self, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        result = dict.fromkeys(post_ids, 0)
        if not post_ids:
            return result
        query = (
            select(post_votes.c.post_id, func.count())
            .where(post_votes.c.post_id.in_(post_ids), post_votes.c.value == 1)
            .group_by(post_votes.c.post_id)
        )
        for post_id, count in await self._database.session().execute(query):
            result[post_id] = int(count)
        return result

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int, offset: int
    ) -> list[ThreadSummary]:
        replies = posts.alias("replies")
        reply_count = (
            select(func.count())
            .where(replies.c.parent_id == posts.c.id, replies.c.visibility == "visible")
            .scalar_subquery()
        )
        # Include active escrow in the SQL ordering before pagination. Closed or
        # accepted questions cannot be promoted; no private account balance is exposed.
        boost_amount = (
            select(credit_accounts.c.balance)
            .select_from(
                credit_question_boosts.join(
                    credit_accounts, credit_accounts.c.key == credit_question_boosts.c.escrow_key
                )
            )
            .where(
                credit_question_boosts.c.question_id == posts.c.id,
                credit_question_boosts.c.closed.is_(False),
                posts.c.kind == "question",
                posts.c.question_state == "open",
                ~exists(
                    select(accepted_answers.c.question_id)
                    .where(accepted_answers.c.question_id == posts.c.id)
                    .correlate(posts)
                ),
            )
            .correlate(posts)
            .scalar_subquery()
        )
        boost_credits = func.coalesce(boost_amount, 0).label("boost_credits")
        query = (
            select(posts, reply_count.label("reply_count"), boost_credits)
            .where(
                posts.c.board_id == board_id,
                posts.c.parent_id.is_(None),
                posts.c.kind == kind,
                posts.c.visibility == "visible",
            )
            .order_by(boost_credits.desc(), posts.c.created_at.desc(), posts.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._database.session().execute(query)).mappings().all()
        return [
            ThreadSummary(
                Post(**{k: v for k, v in row.items() if k not in ("reply_count", "boost_credits")}),
                row["reply_count"],
                boost_credits=row["boost_credits"],
            )
            for row in rows
        ]

    async def list_replies(self, thread_id: UUID) -> list[Post]:
        query = (
            select(posts)
            .where(posts.c.parent_id == thread_id, posts.c.visibility == "visible")
            .order_by(posts.c.created_at, posts.c.id)
        )
        rows = (await self._database.session().execute(query)).mappings().all()
        return [Post(**row) for row in rows]

    # --- Votes (FR-48) ---

    async def get_vote(self, post_id: UUID, voter_id: UUID) -> int | None:
        query = select(post_votes.c.value).where(
            post_votes.c.post_id == post_id, post_votes.c.voter_id == voter_id
        )
        return await self._database.session().scalar(query)

    async def set_vote(self, post_id: UUID, voter_id: UUID, value: int, at: datetime) -> None:
        upsert = pg_insert(post_votes).values(
            post_id=post_id, voter_id=voter_id, value=value, updated_at=at
        )
        await self._database.session().execute(
            upsert.on_conflict_do_update(
                index_elements=[post_votes.c.post_id, post_votes.c.voter_id],
                set_={"value": upsert.excluded.value, "updated_at": upsert.excluded.updated_at},
            )
        )

    async def delete_vote(self, post_id: UUID, voter_id: UUID) -> None:
        await self._database.session().execute(
            delete(post_votes).where(
                post_votes.c.post_id == post_id, post_votes.c.voter_id == voter_id
            )
        )

    async def scores(self, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        result = dict.fromkeys(post_ids, 0)
        if not post_ids:
            return result
        query = (
            select(post_votes.c.post_id, func.sum(post_votes.c.value))
            .where(post_votes.c.post_id.in_(post_ids))
            .group_by(post_votes.c.post_id)
        )
        for post_id, score in await self._database.session().execute(query):
            result[post_id] = int(score)
        return result

    async def votes_of(self, voter_id: UUID, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        if not post_ids:
            return {}
        query = select(post_votes.c.post_id, post_votes.c.value).where(
            post_votes.c.voter_id == voter_id, post_votes.c.post_id.in_(post_ids)
        )
        return dict((await self._database.session().execute(query)).all())

    # --- Accepted answers (FR-49) ---

    async def accepted_answer(self, question_id: UUID) -> UUID | None:
        query = select(accepted_answers.c.answer_id).where(
            accepted_answers.c.question_id == question_id
        )
        return await self._database.session().scalar(query)

    async def add_accepted_answer(self, question_id: UUID, answer_id: UUID, at: datetime) -> None:
        await self._database.session().execute(
            insert(accepted_answers).values(
                question_id=question_id, answer_id=answer_id, accepted_at=at
            )
        )

    # --- Members (FR-50) ---

    async def add_membership(self, membership: Membership) -> None:
        await self._database.session().execute(
            insert(memberships).values(
                id=membership.id,
                user_id=membership.user_id,
                institution_id=membership.institution_id,
                opportunity_id=membership.opportunity_id,
                start_date=membership.start_date,
                end_date=membership.end_date,
            )
        )

    async def member_labels(
        self,
        user_ids: Sequence[UUID],
        *,
        institution_id: UUID | None = None,
        opportunity_id: UUID | None = None,
        today: date,
    ) -> dict[UUID, MemberLabel]:
        if not user_ids or (institution_id is None and opportunity_id is None):
            return {}
        target = (
            memberships.c.opportunity_id == opportunity_id
            if opportunity_id is not None
            else memberships.c.institution_id == institution_id
        )
        current = func.bool_or(
            or_(memberships.c.end_date.is_(None), memberships.c.end_date >= today)
        )
        query = (
            select(memberships.c.user_id, case((current, "current_member"), else_="former_member"))
            .where(memberships.c.user_id.in_(user_ids), target, memberships.c.start_date <= today)
            .group_by(memberships.c.user_id)
        )
        return dict((await self._database.session().execute(query)).all())

    # --- Reports (FR-51) ---

    async def has_open_report(self, reporter_id: UUID, post_id: UUID) -> bool:
        query = select(
            exists().where(
                reports.c.reporter_id == reporter_id,
                reports.c.post_id == post_id,
                reports.c.status == "open",
            )
        )
        return bool(await self._database.session().scalar(query))

    async def add_report(self, report: Report) -> bool:
        # ON CONFLICT on the partial unique index of migration 004: when two reports by the
        # same reporter arrive at once, one is saved and the other is not (no 500).
        saved = await self._database.session().scalar(
            pg_insert(reports)
            .values(
                id=report.id,
                reporter_id=report.reporter_id,
                post_id=report.post_id,
                target_user_id=report.target_user_id,
                reason=report.reason,
                status=report.status,
                created_at=report.created_at,
                resolved_at=report.resolved_at,
            )
            .on_conflict_do_nothing(
                index_elements=["reporter_id", "post_id"],
                index_where=and_(reports.c.status == "open", reports.c.post_id.isnot(None)),
            )
            .returning(reports.c.id)
        )
        return saved is not None
