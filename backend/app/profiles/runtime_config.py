"""Explicit runtime configuration for student profiles and private CVs.

Profile runtime activation is opt-in.

An incomplete configuration must not silently enable private
document storage or external processing.
"""

import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from app.profiles.cv_consent import CvConsentPolicy


class ProfileRuntimeConfigError(ValueError):
    """Sanitized runtime configuration failure."""


def _required(
    environment: Mapping[str, str],
    name: str,
) -> str:
    value = environment.get(name)

    if value is None or not value.strip():
        raise ProfileRuntimeConfigError(f"Missing required profile runtime setting: {name}.")

    return value


@dataclass(frozen=True, slots=True)
class ProfileRuntimeConfig:
    """Configuration shared by the API and background workers."""

    database_url: URL = field(repr=False)
    storage_root: Path
    consent_policy: CvConsentPolicy
    storage_id: UUID

    pool_size: int = 5

    max_uploads: int = 2
    max_pdf_extractions: int = 2

    upload_window: timedelta = timedelta(minutes=5)
    cleanup_retry_delay: timedelta = timedelta(minutes=1)

    summary_lease: timedelta = timedelta(minutes=5)
    summary_retry_delay: timedelta = timedelta(minutes=5)

    worker_poll_seconds: float = 2.0

    def __post_init__(self) -> None:
        if self.database_url.drivername != "postgresql+asyncpg" or not self.database_url.database:
            raise ProfileRuntimeConfigError(
                "Profile runtime requires an async PostgreSQL database URL."
            )

        if not self.storage_root.is_absolute():
            raise ProfileRuntimeConfigError("Private CV storage must use an absolute path.")

        if not isinstance(self.storage_id, UUID) or self.storage_id.int == 0:
            raise ProfileRuntimeConfigError("Private CV storage identity must be a nonzero UUID.")

        for value in (
            self.pool_size,
            self.max_uploads,
            self.max_pdf_extractions,
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ProfileRuntimeConfigError(
                    "Runtime concurrency limits must be positive integers."
                )

        for duration in (
            self.upload_window,
            self.cleanup_retry_delay,
            self.summary_lease,
            self.summary_retry_delay,
        ):
            if duration <= timedelta(0):
                raise ProfileRuntimeConfigError("Runtime durations must be positive.")

        if not math.isfinite(self.worker_poll_seconds) or self.worker_poll_seconds <= 0:
            raise ProfileRuntimeConfigError("Worker polling interval must be positive and finite.")

    @classmethod
    def from_env(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> "ProfileRuntimeConfig | None":
        """Load explicit runtime configuration.

        Disabled runtime returns None without opening a database
        connection or creating a storage directory.
        """

        env = os.environ if environment is None else environment

        enabled = env.get(
            "SYNAPSEITU_PROFILES_ENABLED",
            "0",
        )

        if enabled == "0":
            return None

        if enabled != "1":
            raise ProfileRuntimeConfigError("SYNAPSEITU_PROFILES_ENABLED must be 0 or 1.")

        database = _required(
            env,
            "SYNAPSEITU_PROFILES_DATABASE_URL",
        )

        root = _required(
            env,
            "SYNAPSEITU_PRIVATE_CV_ROOT",
        )

        storage_id_text = _required(env, "SYNAPSEITU_PRIVATE_CV_STORAGE_ID")
        try:
            storage_id = UUID(storage_id_text)
        except (ValueError, TypeError):
            raise ProfileRuntimeConfigError("Invalid private CV storage identity.") from None

        revision = _required(
            env,
            "SYNAPSEITU_CV_CONSENT_REVISION",
        )

        services_json = _required(
            env,
            "SYNAPSEITU_CV_EXTERNAL_SERVICES",
        )

        try:
            database_url = make_url(database)

            services = json.loads(
                services_json,
            )

            if not isinstance(services, list) or not all(
                isinstance(item, str) for item in services
            ):
                raise ValueError

            policy = CvConsentPolicy(
                revision=revision,
                external_services=tuple(services),
            )

        except (ArgumentError, ValueError, TypeError):
            # Database URLs and configuration values may contain
            # credentials or other sensitive information.
            raise ProfileRuntimeConfigError(
                "Invalid profile runtime database or consent configuration."
            ) from None

        return cls(
            database_url=database_url,
            storage_root=Path(root),
            storage_id=storage_id,
            consent_policy=policy,
        )
