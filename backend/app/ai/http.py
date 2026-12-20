"""Shared HTTP helper for OpenAI-compatible servers (Ollama, DeepInfra, vLLM and others)."""

import json
from typing import Any

import httpx

from app.ai.errors import AIProviderError, AIResponseError, AITimeoutError

# Rate limits and server errors can pass; other errors (bad key, bad request) will not.
RETRYABLE_STATUS = {408, 409, 429}


async def post_json(
    client: httpx.AsyncClient,
    url: str,
    api_key: str,
    body: dict[str, Any],
    timeout_s: float,
    *,
    max_bytes: int | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """POST a JSON body and return the JSON object of the answer.

    ``max_bytes`` stops reading a longer answer. A body that is not a JSON object raises
    ``AIResponseError`` without its text, which can contain our prompt (NFR-07).
    """
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    headers.update(extra_headers or {})
    try:
        async with client.stream(
            "POST", url, json=body, headers=headers, timeout=timeout_s
        ) as resp:
            if resp.status_code >= 400:
                retryable = resp.status_code >= 500 or resp.status_code in RETRYABLE_STATUS
                # The body can contain our prompt, so only the status goes into the message.
                raise AIProviderError(
                    f"{url} returned HTTP {resp.status_code}", retryable=retryable
                )
            content = bytearray()
            async for chunk in resp.aiter_bytes():
                content += chunk
                if max_bytes is not None and len(content) > max_bytes:
                    raise AIResponseError(f"the answer is longer than {max_bytes} bytes")
    except httpx.TimeoutException as err:
        raise AITimeoutError(f"no answer from {url} within {timeout_s} s") from err
    except httpx.TransportError as err:
        raise AIProviderError(f"cannot reach {url}: {err}", retryable=True) from err
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        raise AIResponseError("the answer is not valid JSON") from None
    if not isinstance(data, dict):
        raise AIResponseError("the answer is not a JSON object")
    return data
