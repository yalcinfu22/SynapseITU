"""Configured Discovery recipient boundary.

Deployment approval is necessary but does not replace current
source, consent, recipient or account authorization.
"""

import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from app.ai import build_embedding_client
from app.ai.config import LOOPBACK_OLLAMA_URL, AISettings
from app.ai.embeddings import Kind, Vector

LOCAL_URL = LOOPBACK_OLLAMA_URL
ALLOWLIST_ENV = "DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS"


class DiscoveryRecipientDenied(RuntimeError):
    """The actual standalone embedding recipient is not approved."""


def _denied() -> DiscoveryRecipientDenied:
    return DiscoveryRecipientDenied("Discovery embedding recipient unavailable.")


def _valid_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and not any(character.isspace() for character in value)
        )
    except ValueError:
        return False


def _approved_recipients(settings: AISettings) -> tuple[tuple[str, str], ...]:
    configured = os.getenv(ALLOWLIST_ENV)
    if configured is None:
        defaults = AISettings()
        if settings.local_ai_compose:
            return tuple((url, defaults.embedding_model) for url in settings.private_model_urls)
        return (
            (defaults.embedding_base_url, defaults.embedding_model),
            (LOCAL_URL, defaults.embedding_model),
        )

    try:
        entries = json.loads(configured)
    except (ValueError, TypeError):
        raise _denied() from None

    if not isinstance(entries, list) or not entries:
        raise _denied()

    approved = []
    for entry in entries:
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or any(type(value) is not str or not value for value in entry)
            or not _valid_url(entry[0])
            or not entry[1].strip()
        ):
            raise _denied()
        approved.append((entry[0], entry[1]))

    return tuple(approved)


def _validate_settings(
    settings: AISettings,
    approved: tuple[tuple[str, str], ...],
) -> None:
    if (
        type(settings) is not AISettings
        or (settings.embedding_base_url, settings.embedding_model) not in approved
        or not _valid_url(settings.embedding_base_url)
        or settings.embedding_api_key != ""
        or type(settings.embedding_dimensions) is not int
        or settings.embedding_dimensions != AISettings().embedding_dimensions
        or type(settings.embedding_timeout_s) not in (int, float)
        or not math.isfinite(settings.embedding_timeout_s)
        or settings.embedding_timeout_s <= 0
    ):
        raise _denied()


@dataclass(frozen=True, slots=True)
class LocalDiscoveryEmbedder:
    """Use the shared factory and an application-owned HTTP client."""

    settings: AISettings = field(default_factory=AISettings.from_env)
    approved_recipients: tuple[tuple[str, str], ...] = field(
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        if type(self.settings) is not AISettings:
            raise _denied()
        object.__setattr__(self, "approved_recipients", _approved_recipients(self.settings))
        _validate_settings(self.settings, self.approved_recipients)

    async def embed(self, texts: Sequence[str], *, kind: Kind, feature: str) -> list[Vector]:
        _validate_settings(self.settings, self.approved_recipients)
        if feature != "discovery" or kind not in ("query", "document"):
            raise _denied()

        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            embedder = build_embedding_client(self.settings, client=client)
            return await embedder.embed(texts, kind=kind, feature=feature)


def require_local_recipient(embedder: object) -> None:
    """Reject arbitrary adapters even with permissive policy."""
    if type(embedder) is not LocalDiscoveryEmbedder:
        raise _denied()

    _validate_settings(embedder.settings, embedder.approved_recipients)
