"""A user's posts, votes, memberships and reports in the data export (#140; migrations 003, 004).

Posts of other users appear only by their thread title and link, as on the pages. A report
names what was reported, never the reported person; reports about the user are not exported,
so the export never reveals who reported them.
"""

from sqlalchemy import text

from app.auth.current_user import CurrentUser
from app.data_export.archive import Description, ExportFile, list_files
from app.data_export.budget import read_rows
from app.db import Database

# The board of a post as words: "general", "institution: …" or "opportunity: …".
_BOARD = """
    CASE b.scope WHEN 'general' THEN 'general'
                 WHEN 'institution' THEN 'institution: ' || bi.name
                 ELSE 'opportunity: ' || bo.title END
"""
_BOARD_JOINS = """
    JOIN group_boards AS b ON b.id = p.board_id
    LEFT JOIN institutions AS bi ON bi.id = b.institution_id
    LEFT JOIN opportunities AS bo ON bo.id = b.opportunity_id
"""
# The link of a post on the website (the same form as the knowledge search, WBS-10.1).
_LINK = """
    CASE WHEN p.parent_id IS NULL THEN '/posts/' || p.id
         ELSE '/posts/' || p.parent_id || '#post-' || p.id END
"""

_POSTS = text(f"""
    SELECT {_BOARD} AS board, p.kind, COALESCE(t.title, p.title) AS thread_title,
           p.body, p.visibility, p.created_at, p.updated_at AS last_changed_at, {_LINK} AS link
    FROM posts AS p LEFT JOIN posts AS t ON t.id = p.parent_id {_BOARD_JOINS}
    WHERE p.author_id = :id
    ORDER BY p.created_at, p.id
""")

_VOTES = text(f"""
    SELECT CASE v.value WHEN 1 THEN 'up' ELSE 'down' END AS vote, p.kind,
           COALESCE(t.title, p.title) AS thread_title, v.updated_at AS voted_at, {_LINK} AS link
    FROM post_votes AS v JOIN posts AS p ON p.id = v.post_id
    LEFT JOIN posts AS t ON t.id = p.parent_id
    WHERE v.voter_id = :id
    ORDER BY v.updated_at, v.post_id
""")

_MEMBERSHIPS = text("""
    SELECT CASE WHEN m.institution_id IS NOT NULL THEN 'institution: ' || i.name
                ELSE 'opportunity: ' || o.title END AS member_of,
           m.start_date, m.end_date
    FROM memberships AS m
    LEFT JOIN institutions AS i ON i.id = m.institution_id
    LEFT JOIN opportunities AS o ON o.id = m.opportunity_id
    WHERE m.user_id = :id
    ORDER BY m.start_date, m.id
""")

_REPORTS = text(f"""
    SELECT CASE WHEN r.post_id IS NOT NULL THEN 'post'
                WHEN r.target_user_id IS NOT NULL THEN 'user'
                ELSE 'no longer available' END AS reported,
           COALESCE(t.title, p.title) AS thread_title,
           CASE WHEN p.id IS NULL THEN NULL ELSE {_LINK} END AS link,
           r.reason, r.status, r.created_at AS reported_at, r.resolved_at
    FROM reports AS r
    LEFT JOIN posts AS p ON p.id = r.post_id
    LEFT JOIN posts AS t ON t.id = p.parent_id
    WHERE r.reporter_id = :id
    ORDER BY r.created_at, r.id
""")


class BoardsExporter:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def export(self, user: CurrentUser) -> list[ExportFile]:
        session = self._database.session()
        params = {"id": user.id}

        async def rows(query):
            return await read_rows(session, query, params)

        return [
            *list_files(
                "board_posts",
                await rows(_POSTS),
                Description(
                    "Panolarda yazdığınız konular ve yanıtlar.",
                    "The threads and replies you wrote on the boards.",
                ),
            ),
            *list_files(
                "board_votes",
                await rows(_VOTES),
                Description("Gönderilere verdiğiniz oylar.", "Your votes on posts."),
            ),
            *list_files(
                "board_memberships",
                await rows(_MEMBERSHIPS),
                Description(
                    "Kurum ve fırsat üyelikleriniz (pano etiketleri).",
                    "Your institution and opportunity memberships (board labels).",
                ),
            ),
            *list_files(
                "reports",
                await rows(_REPORTS),
                Description(
                    "Yaptığınız şikâyetler ve durumları.",
                    "The reports you made and their status.",
                ),
            ),
        ]
