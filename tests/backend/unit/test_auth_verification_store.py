from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.auth.tokens import generate_opaque_token
from app.auth.verification_store import VerificationStore


def db_with(*results):
    return Mock(
        in_transaction=Mock(return_value=True),
        scalar=AsyncMock(side_effect=results),
        execute=AsyncMock(),
    )


async def test_requires_a_caller_transaction():
    db = db_with()
    db.in_transaction.return_value = False
    with pytest.raises(RuntimeError):
        await VerificationStore(db).consume_and_verify(uuid4(), generate_opaque_token())
    db.scalar.assert_not_awaited()


async def test_issue_binds_the_credential_to_the_pending_mailbox():
    token = generate_opaque_token()
    uid = uuid4()
    db = db_with("a@example.test", "b@example.test", "b@example.test")
    store = VerificationStore(db)
    assert await store.record_issued_token(uid, "a@example.test", token)
    assert not await store.record_issued_token(uid, "a@example.test", token)
    assert await store.record_issued_token(uid, "b@example.test", token)
    params = [call.args[1] for call in db.execute.await_args_list]
    assert len(params) == 2 and params[0]["digest"] != params[1]["digest"]
    assert all(token not in str(p) for p in params)


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([None], "invalid"),
        (["a@example.test", None], "invalid"),
        (["a@example.test", True, None], "domain_not_allowed"),
        (["a@example.test", True, uuid4(), False], "invalid"),
        (["a@example.test", True, uuid4(), True], "verified"),
    ],
)
async def test_only_eligible_consumed_proof_can_update_account(results, expected):
    db = db_with(*results)
    result = await VerificationStore(db).consume_and_verify(uuid4(), generate_opaque_token())
    assert result == expected
    assert db.scalar.await_count == len(results)
    db.execute.assert_not_awaited()
