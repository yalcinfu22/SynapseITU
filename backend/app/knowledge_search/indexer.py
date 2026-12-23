"""Embeds new and changed posts for the knowledge search (WBS-10.1).

    python -m app.knowledge_search.indexer [--batch-size 32]

Run it on a schedule (or after a seed). It reads ``DATABASE_URL`` and the embedding settings
of ``app.ai.config``; posts whose text did not change are not embedded again. When the
embedding service fails, it stops and the same posts stay pending for the next run.
"""

import argparse
import asyncio
import logging
import os
import sys

from app.admin.service import SettingsReader
from app.ai import build_embedding_client
from app.credits.profile_runtime import SettingsSnapshots
from app.db import Database, create_engine, session_factory
from app.knowledge_search.db_repository import SqlKnowledgeSearchRepository
from app.knowledge_search.service import KnowledgeSearchService

logger = logging.getLogger(__name__)


async def run(database_url: str, batch_size: int) -> int:
    engine = create_engine(database_url)
    try:
        service = KnowledgeSearchService(
            SqlKnowledgeSearchRepository(Database(engine)),
            build_embedding_client(),
            switch=SettingsReader(SettingsSnapshots(session_factory(engine))),
        )
        return await service.index_all(batch_size)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args(argv)
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is not set.", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO)
    saved = asyncio.run(run(database_url, args.batch_size))
    logger.info("embedded %d posts", saved)
    return 0


if __name__ == "__main__":
    sys.exit(main())
