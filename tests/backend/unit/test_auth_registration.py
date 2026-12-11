import asyncio
import logging
from dataclasses import asdict
from threading import get_ident

import pytest

from app.auth import registration
from app.auth.passwords import verify_password
from app.auth.registration import (
    DuplicateRegistrationEmail,
    NewRegistration,
    RegistrationService,
    RegistrationWriteError,
    VerificationDeliveryIntent,
)
from app.errors import ApiError

PASSWORD = "  Synthetic-Cafe\u0301-01  "
EMAIL = "Student@University.Example"
NAME = "Synthetic Student"


class RegistrationStore:
    """Test fake. Each stored pair represents one committed logical transaction."""

    def __init__(self) -> None:
        self.committed: dict[str, tuple[NewRegistration, VerificationDeliveryIntent]] = {}
        self.attempts = 0
        self.fail_write = False

    async def create_pending_registration(
        self, account: NewRegistration, delivery: VerificationDeliveryIntent
    ) -> None:
        self.attempts += 1
        await asyncio.sleep(0)
        if account.email in self.committed:
            raise DuplicateRegistrationEmail(f"private database value: {account.email}")
        staged = (account, delivery)
        if self.fail_write:
            raise RegistrationWriteError(f"private database value: {account.email}")
        self.committed[account.email] = staged


@pytest.fixture
def store() -> RegistrationStore:
    return RegistrationStore()


async def register(store: RegistrationStore, **changes: str) -> registration.RegistrationResult:
    fields = {"name": NAME, "email": EMAIL, "password": PASSWORD, "role": "student"} | changes
    return await RegistrationService(store).register(**fields)


@pytest.mark.parametrize("role", ["student", "owner"])
async def test_registers_only_a_pending_account_and_an_intent(
    store: RegistrationStore, role: str
) -> None:
    result = await register(store, name=f"  {NAME}  ", email=f"  {EMAIL}  ", role=role)

    account, delivery = store.committed[EMAIL.lower()]
    assert store.attempts == 1
    assert account.name == NAME
    assert account.email == EMAIL.lower()
    assert account.role == role
    assert account.verified_at is None
    assert account.suspended_at is None
    assert asdict(result) == {"role": role, "verified": False, "suspended": False}
    assert asdict(delivery) == {"user_id": account.id}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("role", "admin"),
        ("role", "visitor"),
        ("role", "Student"),
        ("name", "\t  "),
        ("name", "Invalid\nName"),
        ("email", "student"),
        ("email", "@university.example"),
        ("email", "a b@university.example"),
        ("email", "a..b@university.example"),
        ("email", "student@@university.example"),
        ("email", "student@university"),
        ("email", "student@-university.example"),
        ("email", "é@university.example"),
        ("email", "a" * 65 + "@university.example"),
        ("password", "x" * 9),
    ],
)
async def test_validation_rejects_invalid_fields_before_persistence(
    store: RegistrationStore, field: str, value: str
) -> None:
    with pytest.raises(ApiError) as caught:
        await register(store, **{field: value})

    assert caught.value.status == 422
    assert caught.value.code == "validation_failed"
    assert caught.value.fields is not None
    assert [error.field for error in caught.value.fields] == [field]
    assert store.attempts == 0
    assert not store.committed


async def test_password_is_hashed_off_the_event_loop_and_preserved_exactly(
    store: RegistrationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    loop_thread = get_ident()
    hash_password = registration.hash_password

    def check_hash_thread(password: str) -> str:
        assert get_ident() != loop_thread
        assert password == PASSWORD
        return hash_password(password)

    monkeypatch.setattr(registration, "hash_password", check_hash_thread)
    await register(store)

    account, _ = store.committed[EMAIL.lower()]
    assert account.password_hash.startswith("$argon2id$")
    assert verify_password(PASSWORD, account.password_hash)
    assert not verify_password(PASSWORD.strip(), account.password_hash)
    assert not verify_password(PASSWORD.replace("e\u0301", "é"), account.password_hash)
    assert PASSWORD not in repr(account)
    assert account.password_hash not in repr(account)
    assert account.email not in repr(account)
    assert account.name not in repr(account)


async def test_duplicate_normalized_email_leaves_the_original_pair(
    store: RegistrationStore, caplog: pytest.LogCaptureFixture
) -> None:
    await register(store)
    original = store.committed.copy()

    with caplog.at_level(logging.DEBUG), pytest.raises(ApiError) as caught:
        await register(store, email=f" {EMAIL.upper()} ", role="owner")

    assert caught.value.status == 409
    assert caught.value.code == "registration_conflict"
    assert caught.value.__context__ is None
    assert store.attempts == 2
    assert store.committed == original
    assert EMAIL.lower() not in str(caught.value)
    assert EMAIL.lower() not in caplog.text


async def test_competing_callers_use_the_repository_uniqueness_result(
    store: RegistrationStore,
) -> None:
    outcomes = await asyncio.gather(
        register(store), register(store, email=EMAIL.upper()), return_exceptions=True
    )

    assert sum(isinstance(outcome, registration.RegistrationResult) for outcome in outcomes) == 1
    errors = [outcome for outcome in outcomes if isinstance(outcome, ApiError)]
    assert [error.code for error in errors] == ["registration_conflict"]
    assert len(store.committed) == 1


async def test_failed_atomic_write_returns_safe_error_and_leaves_no_intent(
    store: RegistrationStore, caplog: pytest.LogCaptureFixture
) -> None:
    store.fail_write = True
    with caplog.at_level(logging.DEBUG), pytest.raises(ApiError) as caught:
        await register(store)

    assert caught.value.status == 503
    assert caught.value.__context__ is None
    assert store.attempts == 1
    assert not store.committed
    for value in (EMAIL.lower(), PASSWORD, NAME):
        assert value not in str(caught.value)
        assert value not in caplog.text


async def test_domain_syntax_is_not_treated_as_institutional_proof(
    store: RegistrationStore,
) -> None:
    result = await register(store, email="student@unlisted.example")

    assert result.verified is False
    assert "student@unlisted.example" in store.committed


async def test_encoding_failure_keeps_plaintext_out_of_the_validation_error(
    store: RegistrationStore, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(ApiError) as caught:
        await register(store, password="synthetic-private-password\ud800")

    assert caught.value.fields is not None
    assert caught.value.fields[0].field == "password"
    assert caught.value.__context__ is None
    assert "synthetic-private-password" not in repr(caught.value.fields)
    assert "synthetic-private-password" not in caplog.text
    assert store.attempts == 0
