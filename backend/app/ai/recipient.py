"""Is the model server of a call on this machine? (NFR-06, NFR-07)

Some texts of a CV can go only to a local model. This is the check of one call: the exact
address, no API key, and a direct connection with no proxy and no redirect. Everything that
the check does not know is not local.
"""

import httpx

from app.ai.config import OLLAMA_URL, AISettings
from app.ai.embeddings import OpenAICompatibleEmbeddingBackend
from app.ai.llm import OpenAICompatibleChatBackend


def is_local_url(settings: AISettings, url: str) -> bool:
    """The addresses of the CV summary, and "localhost", the default of the settings."""
    local = settings.private_model_urls
    return url in local or (url == OLLAMA_URL and settings.local_ai_compose is not True)


def is_local_recipient(backend: object) -> bool:
    if type(backend) is OpenAICompatibleChatBackend:
        url, key = backend.settings.llm_base_url, backend.settings.llm_api_key
    elif type(backend) is OpenAICompatibleEmbeddingBackend:
        url, key = backend.settings.embedding_base_url, backend.settings.embedding_api_key
    else:
        return False
    client = backend.client
    return (
        is_local_url(backend.settings, url)
        and not key
        and type(client) is httpx.AsyncClient
        and not client.trust_env
        and not client.follow_redirects
        and not any(client.event_hooks.values())
    )
