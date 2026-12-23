"""Settings of the AI services, read from environment variables (WBS-14.5).

The code never names a provider: the address, the model and the key decide where calls go
(ADR-0001, ADR-0002). The defaults are a local Ollama; staging and production set the variables
as secrets. See ``backend/.env.example``.
"""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

OLLAMA_URL = "http://localhost:11434/v1"
LOOPBACK_OLLAMA_URL = "http://127.0.0.1:11434/v1"
COMPOSE_OLLAMA_URLS = (
    "http://host.docker.internal:11434/v1",
    "http://ollama:11434/v1",
)


@dataclass(frozen=True)
class AISettings:
    llm_base_url: str = OLLAMA_URL
    llm_model: str = "qwen3.5:4b-q4_K_M"
    llm_api_key: str = field(default="", repr=False)
    llm_timeout_s: float = 12  # NFR-17
    llm_max_retries: int = 2
    # "none" turns off Qwen thinking; an empty value leaves the field out of the request.
    llm_reasoning_effort: str = "none"
    # None leaves the field out of the request, because some models refuse it.
    llm_temperature: float | None = 0
    embedding_base_url: str = OLLAMA_URL
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_api_key: str = field(default="", repr=False)
    embedding_timeout_s: float = 4  # NFR-17
    embedding_dimensions: int = 1024  # database column (WBS-14.3)

    local_ai_compose: bool = False

    @property
    def private_model_urls(self) -> tuple[str, ...]:
        """Exact destinations for local CV and Discovery processing in this deployment."""
        if self.local_ai_compose is True:
            return COMPOSE_OLLAMA_URLS
        return (LOOPBACK_OLLAMA_URL,)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AISettings":
        env = os.environ if env is None else env
        d = cls()
        llm_url = env.get("LLM_BASE_URL", d.llm_base_url)
        llm_key = env.get("LLM_API_KEY", d.llm_api_key)
        # An empty value means None.
        temperature = env.get("LLM_TEMPERATURE")
        llm_temperature: float | None = d.llm_temperature
        if temperature is not None:
            llm_temperature = float(temperature) if temperature.strip() else None
            if llm_temperature is not None and not math.isfinite(llm_temperature):
                raise ValueError("LLM_TEMPERATURE must be a finite number or empty")
        return cls(
            local_ai_compose=env.get("SYNAPSEITU_LOCAL_AI_COMPOSE") == "1",
            llm_base_url=llm_url,
            llm_model=env.get("LLM_MODEL", d.llm_model),
            llm_api_key=llm_key,
            llm_timeout_s=float(env.get("LLM_TIMEOUT_SECONDS", d.llm_timeout_s)),
            llm_max_retries=int(env.get("LLM_MAX_RETRIES", d.llm_max_retries)),
            llm_reasoning_effort=env.get("LLM_REASONING_EFFORT", d.llm_reasoning_effort),
            llm_temperature=llm_temperature,
            embedding_base_url=env.get("EMBEDDING_BASE_URL", llm_url),
            embedding_model=env.get("EMBEDDING_MODEL", d.embedding_model),
            embedding_api_key=env.get("EMBEDDING_API_KEY", llm_key),
            embedding_timeout_s=float(env.get("EMBEDDING_TIMEOUT_SECONDS", d.embedding_timeout_s)),
            embedding_dimensions=int(env.get("EMBEDDING_DIMENSIONS", d.embedding_dimensions)),
        )
