"""WBS-1.1 registration and the handoff to WBS-1.2 verification."""

import re
from dataclasses import dataclass, field
from typing import Literal, Protocol, cast
from uuid import UUID, uuid4

from app.auth.hash_work import run_hash_work
from app.auth.passwords import MIN_PASSWORD_LENGTH, hash_password
from app.errors import ApiError, FieldError, validation_error

RegistrationRole = Literal["student", "owner"]

_EMAIL_ATOM = re.compile(r"[a-z0-9!#$%&'*+/=?^_\x60{|}~-]+")
_DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


@dataclass(frozen=True)
class NewRegistration:
    """Private data for inserting an account before institutional proof."""

    id: UUID = field(repr=False)
    email: str = field(repr=False)
    name: str = field(repr=False)
    password_hash: str = field(repr=False)
    role: RegistrationRole
    verified_at: None = field(default=None, init=False)
    suspended_at: None = field(default=None, init=False)


@dataclass(frozen=True)
class VerificationDeliveryIntent:
    """Outbox handoff. WBS-1.2 resolves the recipient and manages its credential."""

    user_id: UUID = field(repr=False)


@dataclass(frozen=True)
class RegistrationResult:
    """Public acknowledgement of a pending registration."""

    role: RegistrationRole
    verified: bool = field(default=False, init=False)
    suspended: bool = field(default=False, init=False)


class DuplicateRegistrationEmail(Exception):
    """The unique normalized users.email constraint rejected the write."""


class RegistrationWriteError(Exception):
    """The registration transaction failed and was rolled back."""


class RegistrationRepository(Protocol):
    async def create_pending_registration(
        self, account: NewRegistration, delivery: VerificationDeliveryIntent
    ) -> None:
        """Commit the account and durable delivery intent in one transaction.

        Enforce uniqueness at insertion. Translate the users.email uniqueness
        violation to DuplicateRegistrationEmail, and known rolled-back storage
        failures to RegistrationWriteError, with no database details in either.
        The adapter must never send mail here or include a credential in the intent.
        """
        ...


class RegistrationService:
    def __init__(self, repository: RegistrationRepository) -> None:
        self._repository = repository

    async def register(
        self, *, name: str, email: str, password: str, role: str
    ) -> RegistrationResult:
        if role not in ("student", "owner"):
            raise _invalid("role", "invalid_role", "Choose Student or Opportunity Owner.")
        if not isinstance(name, str) or not (name := name.strip()) or not name.isprintable():
            raise _invalid(
                "name", "invalid_name", "Enter a nonblank name with printable characters."
            )
        normalized_email = normalize_email(email)
        password_hash = await _hash_new_password(password)

        account = NewRegistration(
            id=uuid4(),
            email=normalized_email,
            name=name,
            password_hash=password_hash,
            role=cast(RegistrationRole, role),
        )
        delivery = VerificationDeliveryIntent(user_id=account.id)
        try:
            await self._repository.create_pending_registration(account, delivery)
        except DuplicateRegistrationEmail:
            error = ApiError(409, "registration_conflict", "Could not register with these details.")
        except RegistrationWriteError:
            error = ApiError(
                503, "registration_unavailable", "Registration is temporarily unavailable."
            )
        else:
            return RegistrationResult(role=account.role)
        raise error


def normalize_email(email: str) -> str:
    """Support ASCII dot-atom mailboxes at dotted domains. Domain policy belongs to WBS-1.2."""
    if isinstance(email, str):
        candidate = email.strip()
        if candidate.isascii() and len(candidate) <= 254:
            normalized = candidate.lower()
            local, _, domain = normalized.rpartition("@")
            labels = domain.split(".")
            if (
                0 < len(local) <= 64
                and all(_EMAIL_ATOM.fullmatch(part) for part in local.split("."))
                and len(labels) >= 2
                and all(_DOMAIN_LABEL.fullmatch(label) for label in labels)
                and not labels[-1].isdigit()
            ):
                return normalized
    raise _invalid("email", "invalid_email", "Enter a valid email address.")


async def _hash_new_password(password: str) -> str:
    if isinstance(password, str):
        try:
            return await run_hash_work(hash_password, password)
        except ValueError:
            pass
    raise _invalid(
        "password",
        "invalid_password",
        f"Use at least {MIN_PASSWORD_LENGTH} characters and valid UTF-8.",
    )


def _invalid(field: str, code: str, message: str) -> ApiError:
    return validation_error([FieldError(field=field, code=code, message=message)])
