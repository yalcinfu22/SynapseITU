"""FR-07 / US-03. Real cryptography and service policy, with a test-only store."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.passwords import verify_password
from app.auth.recovery import PasswordRecovery
from app.auth.tokens import digest_opaque_token
from app.errors import ApiError

START = datetime(2026, 12, 6, tzinfo=UTC)
EMAIL = "student@example.edu"
PASSWORD = "  synthetic new password  "


class Store:
    def __init__(self):
        self.owner = uuid4()
        self.rows = {}
        self.password_hash = None
        self.revoked = []
        self.after_lock = lambda: None

    @asynccontextmanager
    async def transaction(self):
        yield

    async def schedule_reset(self, email, digest, expiry, intent, enqueue):
        if email == EMAIL:
            self.rows[digest] = expiry
        await enqueue(self, intent)

    async def active_reset_owner(self, digest, now):
        if digest in self.rows and now < self.rows[digest]:
            return self.owner

    async def reset_recipient(self, digest, now):
        if await self.active_reset_owner(digest, now):
            return EMAIL

    async def lock_user(self, owner):
        assert owner == self.owner
        self.after_lock()

    async def consume_reset(self, digest, owner, now):
        if await self.active_reset_owner(digest, now) == owner:
            del self.rows[digest]
            return True
        return False

    async def replace_password(self, owner, encoded):
        assert owner == self.owner
        self.password_hash = encoded

    async def revoke_account_credentials(self, owner, now):
        self.revoked.append(owner)
        self.rows.clear()


@pytest.fixture
def recovery():
    clock = [START]
    repo = Store()
    return PasswordRecovery(repo, b"R" * 32, clock=lambda: clock[0]), repo, clock


async def request(service, email=EMAIL):
    intents = []

    async def enqueue(db, intent):
        intents.append(intent)

    assert await service.request(email, enqueue) is None
    (intent,) = intents
    return intent


async def test_requests_are_generic_and_retry_does_not_extend_or_replace_token(recovery, caplog):
    service, db, clock = recovery
    intent = await request(service, "  " + EMAIL.upper())
    delivered = await service.prepare_delivery(intent)
    assert delivered.email == EMAIL
    assert set(db.rows) == {digest_opaque_token(delivered.token)}
    assert db.rows[digest_opaque_token(delivered.token)] == START + timedelta(minutes=30)
    for private in (delivered.token, EMAIL):
        assert private not in repr(intent) + repr(delivered) + caplog.text
    for address in ("unknown@example.edu", "malformed"):
        assert await service.prepare_delivery(await request(service, address)) is None
    clock[0] += timedelta(minutes=30, microseconds=-1)
    assert (await service.prepare_delivery(intent)).token == delivered.token
    clock[0] += timedelta(microseconds=1)
    assert await service.prepare_delivery(intent) is None


async def test_reset_replaces_exact_password_and_invalidates_other_links(recovery):
    service, db, _ = recovery
    first, second = await request(service), await request(service)
    mail = await service.prepare_delivery(first)
    other = await service.prepare_delivery(second)
    assert mail.token != other.token
    await service.complete(mail.token, PASSWORD)
    assert verify_password(PASSWORD, db.password_hash)
    assert not verify_password(PASSWORD.strip(), db.password_hash)
    assert db.revoked == [db.owner]
    assert await service.prepare_delivery(second) is None
    for token in (mail.token, other.token, first.nonce, "malformed"):
        with pytest.raises(ApiError) as e:
            await service.complete(token, PASSWORD)
        assert e.value.code == "invalid_reset"


@pytest.mark.parametrize("password", ["short", "private-password\ud800"])
async def test_invalid_new_password_preserves_reset(recovery, password):
    service, db, _ = recovery
    intent = await request(service)
    mail = await service.prepare_delivery(intent)
    with pytest.raises(ApiError) as e:
        await service.complete(mail.token, password)
    assert e.value.code == "validation_failed"
    assert password not in repr(e.value.fields)
    assert await service.prepare_delivery(intent) == mail
    assert db.password_hash is None and not db.revoked


async def test_expiry_rechecked_after_hashing_and_user_lock(recovery):
    service, db, clock = recovery
    mail = await service.prepare_delivery(await request(service))

    def expire():
        clock[0] = START + timedelta(minutes=30)

    db.after_lock = expire
    with pytest.raises(ApiError) as e:
        await service.complete(mail.token, PASSWORD)
    assert e.value.code == "invalid_reset"
    assert db.password_hash is None and not db.revoked


def test_missing_delivery_key_fails_closed():
    with pytest.raises(ValueError):
        PasswordRecovery(Store(), b"")


async def test_wrong_worker_key_cannot_reconstruct_link(recovery):
    service, db, clock = recovery
    intent = await request(service)
    other = PasswordRecovery(db, b"T" * 32, clock=lambda: clock[0])
    assert await other.prepare_delivery(intent) is None
    assert await service.prepare_delivery(intent) is not None


async def test_revocation_requires_existing_transaction():
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.auth.storage import SqlAuthRepository

    async with AsyncSession() as db:
        with pytest.raises(RuntimeError, match="caller-owned transaction"):
            await SqlAuthRepository(db).revoke_account_credentials(uuid4(), START)
        assert not db.in_transaction()


async def test_isolated_http_reset_flow(monkeypatch, caplog):
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.auth import api
    from app.main import create_app

    store = Store()
    monkeypatch.setattr(api, "SqlAuthRepository", lambda db: store)
    intents = []

    async def enqueue(db, intent):
        intents.append(intent)

    class RequestPolicy:
        def clear_refresh(self, response):
            response.delete_cookie("test-refresh")

        def check_request(self, request):
            if request.headers.get("origin") != "https://test.example":
                raise ApiError(403, "forbidden", "Request denied.")

    app = create_app()
    path = "/auth/password-resets"
    assert path not in app.openapi()["paths"]
    app.include_router(
        api.recovery_router(async_sessionmaker(), b"R" * 32, enqueue, RequestPolicy())
    )
    headers = {"origin": "https://test.example"}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://test.example"
    ) as client:
        assert (await client.post(path, json={"email": EMAIL})).status_code == 403
        assert not intents
        for address in (EMAIL, "absent@example.edu", "malformed"):
            response = await client.post(path, json={"email": address}, headers=headers)
            assert (response.status_code, response.content, response.headers["cache-control"]) == (
                202,
                b"",
                "no-store",
            )
        assert len(intents) == 3
        mail = await PasswordRecovery(store, b"R" * 32).prepare_delivery(intents[0])
        assert mail.email == EMAIL
        body = {"token": mail.token, "password": PASSWORD}
        success = await client.post(path + "/complete", json=body, headers=headers)
        assert success.status_code == 204 and not success.content and not success.cookies
        replay = await client.post(path + "/complete", json=body, headers=headers)
        assert replay.status_code == 422 and replay.json()["error"]["code"] == "invalid_reset"
        assert all(
            value not in replay.text + caplog.text for value in (EMAIL, PASSWORD, mail.token)
        )
