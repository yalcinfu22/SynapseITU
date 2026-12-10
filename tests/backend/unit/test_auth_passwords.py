import logging

import pytest
from argon2 import PasswordHasher, Type, extract_parameters

from app.auth.passwords import hash_password, validate_new_password, verify_password

PASSWORD = "synthetic-password-012"


@pytest.fixture(scope="module")
def password_hash() -> str:
    return hash_password(PASSWORD)


@pytest.mark.parametrize("password", ["", "x" * 9, "é" * 9])
def test_new_password_rejects_fewer_than_ten_characters(password: str) -> None:
    with pytest.raises(ValueError, match="at least 10 characters"):
        validate_new_password(password)


@pytest.mark.parametrize("password", ["x" * 10, "x" * 100, " abcdefgh ", "e\u0301" * 5])
def test_new_password_counts_characters_as_entered(password: str) -> None:
    validate_new_password(password)


def test_hash_rejects_fewer_than_ten_characters() -> None:
    with pytest.raises(ValueError, match="at least 10 characters"):
        hash_password("x" * 9)


def test_hash_uses_argon2id(password_hash: str) -> None:
    assert password_hash.startswith("$argon2id$")
    assert PASSWORD not in password_hash


def test_hash_uses_the_agreed_argon2id_parameters(password_hash: str) -> None:
    parameters = extract_parameters(password_hash)

    assert parameters.type is Type.ID
    assert parameters.memory_cost == 19 * 1024
    assert parameters.time_cost == 2
    assert parameters.parallelism == 1
    assert parameters.salt_len == 16
    assert parameters.hash_len == 32


def test_correct_password_matches(password_hash: str) -> None:
    assert verify_password(PASSWORD, password_hash) is True


def test_incorrect_password_does_not_match(password_hash: str) -> None:
    assert verify_password("different-synthetic-password", password_hash) is False


def test_hashes_have_independent_salts(password_hash: str) -> None:
    second_hash = hash_password(PASSWORD)

    assert password_hash.split("$")[4] != second_hash.split("$")[4]
    assert verify_password(PASSWORD, second_hash) is True


@pytest.mark.parametrize(
    ("password", "changed"),
    [
        (" synthetic-password ", "synthetic-password"),
        ("synthetic-cafe\u0301", "synthetic-café"),
        ("x" * 100 + "a", "x" * 100 + "b"),
    ],
)
def test_hash_and_verify_preserve_the_entire_password(password: str, changed: str) -> None:
    encoded = hash_password(password)

    assert verify_password(password, encoded) is True
    assert verify_password(changed, encoded) is False


def test_verification_does_not_enforce_the_new_password_policy() -> None:
    legacy_hash = PasswordHasher(type=Type.ID).hash("short")

    assert verify_password("short", legacy_hash) is True


@pytest.mark.parametrize("stored_hash", ["", "not-a-hash", "$argon2id$v=19$m=19456,t=2,p=1"])
def test_malformed_hash_does_not_match(stored_hash: str) -> None:
    assert verify_password(PASSWORD, stored_hash) is False


def test_other_argon2_variant_does_not_match() -> None:
    encoded = PasswordHasher(type=Type.I).hash(PASSWORD)

    assert verify_password(PASSWORD, encoded) is False


def test_password_failures_do_not_expose_plaintext(
    caplog: pytest.LogCaptureFixture, password_hash: str
) -> None:
    password = "test-raw"
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ValueError) as error:
            validate_new_password(password)
        assert verify_password(password, password_hash) is False
        assert verify_password(password, "$argon2id$malformed") is False

    assert password not in str(error.value)
    assert password not in caplog.text


def test_password_with_invalid_utf8_fails_without_exposing_plaintext(password_hash: str) -> None:
    password = "synthetic-secret\ud800"
    with pytest.raises(ValueError, match="valid UTF-8") as error:
        hash_password(password)

    assert "synthetic-secret" not in str(error.value)
    assert error.value.__context__ is None
    assert verify_password(password, password_hash) is False
