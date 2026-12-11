from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from app.outbox import FILE_ERASURE, PostgresOutbox


@pytest.mark.parametrize(
    ("failures", "outcome", "attempts"), [(1, "handled", 2), (4, "exhausted", 4)]
)
async def test_file_erasure_retries_and_retains_the_opaque_target_on_exhaustion(
    failures, outcome, attempts, caplog
):
    obj = UUID(int=1)
    row = dict(
        event_key="opaque", topic=FILE_ERASURE, body="{}", attempt_count=0, dispatch_started=False
    )
    state = {"file": obj, "outcome": None}
    in_transaction = False
    db = AsyncMock()

    @asynccontextmanager
    async def transaction():
        nonlocal in_transaction
        assert not in_transaction
        in_transaction = True
        try:
            yield db
        finally:
            in_transaction = False

    async def execute(statement, params):
        sql = str(statement)
        assert in_transaction
        if "SELECT event_key,topic" in sql:
            assert params["topics"] == [FILE_ERASURE]
            value = None if state["outcome"] else row
            return Mock(mappings=lambda: Mock(one_or_none=lambda: value))
        if "attempt_count=attempt_count+1" in sql:
            row["attempt_count"] += 1
        elif "10 seconds" in sql:
            assert "attempt_count=4 THEN 'exhausted'" in sql
            if row["attempt_count"] == 4:
                state["outcome"] = "exhausted"
        elif "DELETE FROM account_erasure_files" in sql:
            state["file"] = None
        elif "SET outcome=:outcome" in sql:
            state["outcome"] = params["outcome"]
        else:
            pytest.fail("Unexpected statement")

    async def scalar(statement, _params):
        if "SELECT object_id" in str(statement):
            return state["file"]
        assert "claim_id=:token" in str(statement)
        return True

    async def remove_if_present(object_id):
        assert not in_transaction and object_id == obj
        if row["attempt_count"] <= failures:
            raise OSError("private storage path")

    db.execute.side_effect = execute
    db.scalar.side_effect = scalar
    queue = PostgresOutbox(Mock(begin=transaction))
    # Advance the fake clock through each lease/backoff interval.
    for _ in range(attempts):
        assert await queue.process_file_erasure(remove_if_present)
    assert not await queue.process_file_erasure(remove_if_present)
    assert state == {"file": obj if outcome == "exhausted" else None, "outcome": outcome}
    assert row["attempt_count"] == attempts
    assert "private storage path" not in caplog.text
