import base64
import json
import logging
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import jwt
import pytest

from app.auth.tokens import (
    AccessTokenConfig,
    InvalidAccessToken,
    create_access_token,
    digest_opaque_token,
    generate_opaque_token,
    opaque_token_expires_at,
    opaque_token_is_expired,
    validate_access_token,
)

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
USER_ID = UUID("d494aeda-ae9a-4137-8ebb-e29aac490d64")
TOKEN_ID = UUID("6ef8c31a-aead-4f72-be34-73b00318a272")
KEY = b"synthetic-signing-secret-tests-01234"
ISSUER = "synapseitu-test"
AUDIENCE = "synapseitu-api"
TOKEN_TYPE = "synapseitu-access+jwt"


@pytest.fixture
def config() -> AccessTokenConfig:
    return AccessTokenConfig(signing_key=KEY, issuer=ISSUER, audience=AUDIENCE)


@pytest.fixture
def payload() -> dict[str, str | int]:
    issued_at = int(NOW.timestamp())
    return {
        "sub": str(USER_ID),
        "jti": str(TOKEN_ID),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued_at,
        "exp": issued_at + 900,
    }


def sign(payload: dict, *, key: bytes | None = KEY, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, key, algorithm=algorithm, headers={"typ": TOKEN_TYPE})


def test_opaque_tokens_have_256_bits_of_random_input_and_distinct_values(monkeypatch) -> None:
    import secrets

    calls = []
    token_urlsafe = secrets.token_urlsafe

    def record_size(nbytes: int) -> str:
        calls.append(nbytes)
        return token_urlsafe(nbytes)

    monkeypatch.setattr(secrets, "token_urlsafe", record_size)
    first, second = generate_opaque_token(), generate_opaque_token()

    assert calls == [32, 32]
    assert first != second
    assert len(base64.urlsafe_b64decode(first + "=")) == 32


def test_opaque_digest_is_stable_for_lookup() -> None:
    first, second = generate_opaque_token(), generate_opaque_token()

    assert digest_opaque_token(first) == digest_opaque_token(first)
    assert digest_opaque_token(first) != digest_opaque_token(second)
    assert len(bytes.fromhex(digest_opaque_token(first))) == 32


@pytest.mark.parametrize(
    ("purpose", "lifetime"), [("verify", timedelta(hours=24)), ("reset", timedelta(minutes=30))]
)
def test_opaque_expiry_is_exclusive_and_timezone_aware(purpose, lifetime: timedelta) -> None:
    expires_at = opaque_token_expires_at(
        purpose, issued_at=NOW.astimezone(timezone(timedelta(hours=3)))
    )

    assert expires_at == NOW + lifetime
    assert expires_at.tzinfo is UTC
    assert not opaque_token_is_expired(expires_at, now=expires_at - timedelta(microseconds=1))
    assert opaque_token_is_expired(expires_at, now=expires_at)
    assert opaque_token_is_expired(expires_at, now=expires_at + timedelta(seconds=1))


def test_refresh_lifetime_is_unset() -> None:
    with pytest.raises(ValueError, match="Unsupported opaque token purpose"):
        opaque_token_expires_at("refresh", issued_at=NOW)  # type: ignore[arg-type]


def test_access_token_round_trip(config: AccessTokenConfig) -> None:
    token = create_access_token(USER_ID, config, now=NOW)
    claims = validate_access_token(token, config, now=NOW)
    second = validate_access_token(create_access_token(USER_ID, config, now=NOW), config, now=NOW)

    assert claims.user_id == USER_ID
    assert isinstance(claims.token_id, UUID)
    assert claims.token_id != second.token_id
    assert claims.issued_at == NOW
    assert claims.expires_at == NOW + timedelta(minutes=15)
    assert claims.expires_at.tzinfo is UTC
    assert jwt.get_unverified_header(token) == {"alg": "HS256", "typ": TOKEN_TYPE}


def test_access_token_expiry_boundary(config: AccessTokenConfig) -> None:
    token = create_access_token(USER_ID, config, now=NOW)
    expiry = NOW + timedelta(minutes=15)

    validate_access_token(token, config, now=expiry - timedelta(microseconds=1))
    with pytest.raises(InvalidAccessToken):
        validate_access_token(token, config, now=expiry)


def test_invalid_signature_and_tampered_payload(config: AccessTokenConfig, payload: dict) -> None:
    token = sign(payload)
    header, _, signature = token.split(".")
    modified = sign(payload | {"sub": str(TOKEN_ID)}).split(".")[1]
    for invalid in (sign(payload, key=b"x" * 32), f"{header}.{modified}.{signature}"):
        with pytest.raises(InvalidAccessToken):
            validate_access_token(invalid, config, now=NOW)


@pytest.mark.parametrize("claim", ["sub", "jti", "iss", "aud", "iat", "exp"])
def test_required_claim_is_present(config: AccessTokenConfig, payload: dict, claim: str) -> None:
    del payload[claim]

    with pytest.raises(InvalidAccessToken):
        validate_access_token(sign(payload), config, now=NOW)


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("sub", "not-a-uuid"),
        ("sub", 12),
        ("jti", "not-a-uuid"),
        ("iss", "wrong-issuer"),
        ("aud", "wrong-audience"),
        ("aud", [AUDIENCE]),
        ("iat", str(int(NOW.timestamp()))),
        ("iat", int(NOW.timestamp()) + 1),
        ("iat", True),
        ("exp", NOW.timestamp() + 900),
        ("exp", int(NOW.timestamp())),
        ("exp", int(NOW.timestamp()) + 901),
    ],
)
def test_malformed_or_out_of_policy_claim(
    config: AccessTokenConfig, payload: dict, claim: str, value: object
) -> None:
    payload[claim] = value

    with pytest.raises(InvalidAccessToken):
        validate_access_token(sign(payload), config, now=NOW)


@pytest.mark.parametrize(("algorithm", "key"), [("none", None), ("HS384", b"x" * 48)])
def test_unsupported_algorithm(
    config: AccessTokenConfig, payload: dict, algorithm: str, key: bytes | None
) -> None:
    with pytest.raises(InvalidAccessToken):
        validate_access_token(sign(payload, key=key, algorithm=algorithm), config, now=NOW)


def test_wrong_token_type(config: AccessTokenConfig, payload: dict) -> None:
    token = jwt.encode(payload, KEY, algorithm="HS256", headers={"typ": "JWT"})

    with pytest.raises(InvalidAccessToken):
        validate_access_token(token, config, now=NOW)


@pytest.mark.parametrize(("claim", "value"), [("nbf", int(NOW.timestamp())), ("role", "admin")])
def test_unexpected_claims_are_rejected(
    config: AccessTokenConfig, payload: dict, claim: str, value: object
) -> None:
    with pytest.raises(InvalidAccessToken):
        validate_access_token(sign(payload | {claim: value}), config, now=NOW)


def test_malformed_header_type_is_rejected(config: AccessTokenConfig, payload: dict) -> None:
    token = jwt.encode(payload, KEY, algorithm="HS256", headers={"typ": ["access"]})

    with pytest.raises(InvalidAccessToken):
        validate_access_token(token, config, now=NOW)


@pytest.mark.parametrize("algorithm", [None, 256, ["HS256"]])
def test_non_string_algorithm_is_rejected(
    config: AccessTokenConfig, payload: dict, algorithm: object
) -> None:
    _, body, signature = sign(payload).split(".")
    header = json.dumps({"alg": algorithm, "typ": TOKEN_TYPE}).encode("ascii")
    segment = base64.urlsafe_b64encode(header).decode("ascii").rstrip("=")

    with pytest.raises(InvalidAccessToken):
        validate_access_token(f"{segment}.{body}.{signature}", config, now=NOW)


def test_oversized_access_token_is_rejected_before_decode(
    config: AccessTokenConfig, monkeypatch
) -> None:
    def unexpected_decode(*args, **kwargs):
        pytest.fail("Oversized token reached the JWT decoder")

    monkeypatch.setattr(jwt, "decode_complete", unexpected_decode)
    with pytest.raises(InvalidAccessToken):
        validate_access_token("a" * 4097, config, now=NOW)


@pytest.mark.parametrize("issued", [-62135596801, 253402300800])
def test_integer_timestamps_outside_datetime_range_are_rejected(
    config: AccessTokenConfig, payload: dict, issued: int
) -> None:
    token = sign(payload | {"iat": issued, "exp": issued + 60})

    with pytest.raises(InvalidAccessToken) as error:
        validate_access_token(token, config, now=NOW)

    assert error.value.__context__ is None


def test_naive_times_are_rejected(config: AccessTokenConfig) -> None:
    naive = NOW.replace(tzinfo=None)

    with pytest.raises(ValueError, match="timezone-aware"):
        create_access_token(USER_ID, config, now=naive)
    with pytest.raises(ValueError, match="timezone-aware"):
        opaque_token_expires_at("verify", issued_at=naive)


@pytest.mark.parametrize(
    ("key", "issuer", "audience"),
    [
        (b"", ISSUER, AUDIENCE),
        (b"short-secret", ISSUER, AUDIENCE),
        (KEY, "", AUDIENCE),
        (KEY, ISSUER, " "),
    ],
)
def test_invalid_or_missing_signing_config(key: bytes, issuer: str, audience: str) -> None:
    with pytest.raises(ValueError) as error:
        AccessTokenConfig(signing_key=key, issuer=issuer, audience=audience)

    assert "short-secret" not in str(error.value)
    assert KEY.decode() not in str(error.value)


def test_token_errors_and_config_repr_do_not_expose_credentials(
    config: AccessTokenConfig, caplog: pytest.LogCaptureFixture
) -> None:
    raw = "synthetic-raw-token"
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(InvalidAccessToken) as access_error:
            validate_access_token(raw, config, now=NOW)
        with pytest.raises(ValueError) as opaque_error:
            digest_opaque_token(raw)

    assert access_error.value.__context__ is None
    for output in (str(access_error.value), str(opaque_error.value), repr(config), caplog.text):
        assert raw not in output
        assert KEY.decode() not in output
