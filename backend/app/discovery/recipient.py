"""Restricted standalone Discovery embedding recipient; no production consent adapter."""

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from app.ai.config import AISettings
from app.ai.embeddings import (
    EmbeddingClient,
    Kind,
    OpenAICompatibleEmbeddingBackend,
    Vector,
)
from app.ai.usage import log_usage

LOCAL_URL = "http://127.0.0.1:11434/v1"
LOCAL_MODEL = "qwen3-embedding:0.6b"
LOCAL_DIMENSIONS = 1024
LOCAL_TIMEOUT_S = 4.0


class DiscoveryRecipientDenied(RuntimeError):
    """The actual standalone embedding recipient is not approved."""


def _validate_settings(settings: AISettings) -> None:
    if (
        type(settings) is not AISettings
        or settings.embedding_base_url != LOCAL_URL
        or settings.embedding_api_key != ""
        or settings.embedding_model != LOCAL_MODEL
        or type(settings.embedding_dimensions) is not int
        or settings.embedding_dimensions != LOCAL_DIMENSIONS
        or type(settings.embedding_timeout_s) not in (int, float)
        or settings.embedding_timeout_s != LOCAL_TIMEOUT_S
    ):
        raise DiscoveryRecipientDenied("Discovery embedding recipient unavailable.")


@dataclass(frozen=True, slots=True)
class LocalDiscoveryEmbedder:
    """Own a fresh client per dispatch; use only the pinned loopback configuration.

    Application policy must still authorize this recipient and the source values.
    No arbitrary HTTP client, hooks, proxy, credentials or usage sink is accepted.
    The receiving process and log routing remain deployment trust boundaries.
    """

    settings: AISettings

    def __post_init__(self) -> None:
        _validate_settings(self.settings)

    async def embed(self, texts: Sequence[str], *, kind: Kind, feature: str) -> list[Vector]:
        _validate_settings(self.settings)
        if feature != "discovery" or kind not in ("query", "document"):
            raise DiscoveryRecipientDenied("Discovery embedding recipient unavailable.")

        # Reconstruct the exact authorized embedding configuration rather than
        # retaining mutable client/backend objects or environment-derived values.
        settings = AISettings(
            embedding_base_url=LOCAL_URL,
            embedding_model=LOCAL_MODEL,
            embedding_api_key="",
            embedding_dimensions=LOCAL_DIMENSIONS,
            embedding_timeout_s=LOCAL_TIMEOUT_S,
        )
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            backend = OpenAICompatibleEmbeddingBackend(settings, client=client)
            embedder = EmbeddingClient(
                backend,
                dimensions=LOCAL_DIMENSIONS,
                timeout_s=LOCAL_TIMEOUT_S,
                on_usage=log_usage,
            )
            return await embedder.embed(texts, kind=kind, feature=feature)


def require_local_recipient(embedder: object) -> None:
    """Reject arbitrary adapters even when the processing policy is permissive."""
    if type(embedder) is not LocalDiscoveryEmbedder:
        raise DiscoveryRecipientDenied("Discovery embedding recipient unavailable.")
    _validate_settings(embedder.settings)
