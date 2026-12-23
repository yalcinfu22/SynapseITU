"""Owned transport for the provisional local-only CV summary policy.

This is a narrow deployment contract, not an attestation of the process
serving a trusted local endpoint. Only trusted application composition may construct
this adapter. The optional MockTransport is an offline test seam.
"""

import httpx
from pydantic import BaseModel

from app.ai.config import LOOPBACK_OLLAMA_URL, AISettings
from app.ai.errors import AIProviderError
from app.ai.llm import ChatReply, Message, OpenAICompatibleChatBackend

LOCAL_CV_BASE_URL = LOOPBACK_OLLAMA_URL


class LocalCvChatBackend(OpenAICompatibleChatBackend):
    """Use an owned, direct client without proxy or redirect configuration."""

    def __init__(
        self,
        settings: AISettings,
        *,
        transport: httpx.MockTransport | None = None,
    ) -> None:
        if transport is not None and type(transport) is not httpx.MockTransport:
            raise ValueError("Only an offline mock transport may be injected.")
        client = httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        )
        super().__init__(settings, client=client)
        self._owned_client = client

    def recipient_is_local(self) -> bool:
        """Deny unknown destinations and unapproved client replacement."""
        return (
            self.settings.llm_base_url in self.settings.private_model_urls
            and not self.settings.llm_api_key
            and self.client is self._owned_client
            and not self.client.is_closed
            and not self.client.trust_env
            and not self.client.follow_redirects
            and not any(self.client.event_hooks.values())
        )

    async def complete(self, messages: list[Message], schema: type[BaseModel]) -> ChatReply:
        # Check every actual generation request, including gateway retries.
        if not self.recipient_is_local():
            raise AIProviderError("CV summary recipient is not authorized.", retryable=False)
        return await super().complete(messages, schema)
