"""PostgreSQL storage of boards and posts (ADR-0003; tables of migration 003)."""

from contextlib import AbstractAsyncContextManager
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Column,
    DateTime,
    MetaData,
    Table,
    Text,
    and_,
    exists,
    func,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.boards.models import Board, Post, ThreadKind, ThreadSummary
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

    async def get_post(self, post_id: UUID) -> Post | None:
        row = (
            (await self._database.session().execute(select(posts).where(posts.c.id == post_id)))
            .mappings()
            .first()
        )
        return Post(**row) if row else None

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int, offset: int
    ) -> list[ThreadSummary]:
        replies = posts.alias("replies")
        reply_count = (
            select(func.count())
            .where(replies.c.parent_id == posts.c.id, replies.c.visibility == "visible")
            .scalar_subquery()
        )
        query = (
            select(posts, reply_count.label("reply_count"))
            .where(
                posts.c.board_id == board_id,
                posts.c.parent_id.is_(None),
                posts.c.kind == kind,
                posts.c.visibility == "visible",
            )
            .order_by(posts.c.created_at.desc(), posts.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._database.session().execute(query)).mappings().all()
        return [
            ThreadSummary(
                Post(**{k: v for k, v in row.items() if k != "reply_count"}), row["reply_count"]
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
