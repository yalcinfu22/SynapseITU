"""Password policy and Argon2id storage for WBS-1.1."""

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 10

# OWASP's 19 MiB profile limits per-request memory while retaining two iterations.
_hasher = PasswordHasher(
    type=Type.ID,
    memory_cost=19 * 1024,
    time_cost=2,
    parallelism=1,
    salt_len=16,
    hash_len=32,
)


def validate_new_password(password: str) -> None:
    """Enforce the minimum length when a password is set or changed."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")


def hash_password(password: str) -> str:
    """Validate and hash a new password as entered."""
    validate_new_password(password)
    try:
        return _hasher.hash(password)
    except UnicodeEncodeError:
        # The encoding exception carries the original string.
        pass
    raise ValueError("Password must be valid UTF-8.")


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a trusted stored Argon2id hash without applying the new-password policy."""
    if not stored_hash.startswith("$argon2id$"):
        return False

    try:
        return _hasher.verify(stored_hash, password)
    except (InvalidHashError, VerificationError, UnicodeEncodeError):
        return False
