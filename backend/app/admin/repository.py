"""Persistence contracts for app_settings and admin_audit_events (ADR-0003)."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from app.admin.models import SettingsAuditEvent, SettingValue


class SettingsWriteError(Exception):
    """A settings or audit write failed and the transaction was rolled back."""


class SettingsReadRepository(Protocol):
    async def read_settings(self, keys: Sequence[str]) -> Mapping[str, SettingValue]:
        """Read the requested keys in one current snapshot, omitting absent rows."""
        ...


class SettingsRepository(SettingsReadRepository, Protocol):
    async def set_with_audit(self, value: SettingValue, audit: SettingsAuditEvent) -> None:
        """Upsert audit.target_ref and insert one audit event in the same transaction.

        Use audit.occurred_at for the setting's updated_at. Return only after commit.
        Roll back both records on failure and report known rollbacks as SettingsWriteError.
        """
        ...
