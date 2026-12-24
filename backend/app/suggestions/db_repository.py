"""Terms of public data for the suggestions: published opportunities and imported university
programs (ADR-0003). An opportunity is public once it was published (``published_at``), also
when it is closed or archived later. A draft, also one archived without ever being published,
is not, so its terms are never suggested (as in the Discovery catalogue)."""

from collections.abc import Sequence

from sqlalchemy import text

from app.db import Database
from app.suggestions.service import Kind

# Bounded: a suggestion list needs the common terms, not every one ever written.
LIMIT = 2000

_SKILLS = text(
    """
    SELECT DISTINCT r.threshold ->> 'skill' AS term
    FROM opportunity_requirements r
    JOIN opportunities o ON o.id = r.opportunity_id
    WHERE o.published_at IS NOT NULL AND r.rule_type = 'skill'
    LIMIT :limit
    """
)

_FIELDS = text(
    """
    SELECT term FROM (
        SELECT jsonb_array_elements_text(r.threshold -> 'fields') AS term
        FROM opportunity_requirements r
        JOIN opportunities o ON o.id = r.opportunity_id
        WHERE o.published_at IS NOT NULL AND r.rule_type = 'field_of_study'
        UNION
        SELECT payload ->> 'department' AS term
        FROM university_records
        WHERE record_type = 'program' AND archived_at IS NULL
    ) AS terms
    WHERE term IS NOT NULL
    LIMIT :limit
    """
)


class SqlSuggestionRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def terms(self, kind: Kind) -> Sequence[str]:
        query = {"skill": _SKILLS, "field_of_study": _FIELDS}.get(kind)
        if query is None:
            return []  # interests come from the catalogue only
        async with self.database.transaction():
            result = await self.database.session().execute(query, {"limit": LIMIT})
            return [row.term for row in result if row.term]
