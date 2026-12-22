"""Token usage of AI calls (WBS-14.5, WBS-16.5).

Every call reports one ``Usage`` record, also when it fails, because failed attempts cost
tokens too. The record has counts only: never prompts, answers or other personal data (NFR-07).

``log_usage`` also hands each record to ``recorder``. The recorder keeps records only while a
usage store runs in this process (``app.ai.usage_store``, #231); otherwise it drops them.
"""

import logging
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

logger = logging.getLogger("app.ai.usage")


@dataclass(frozen=True)
class Usage:
    feature: str  # the calling feature, for example "cv_summary"
    kind: Literal["llm", "embedding"]
    model: str
    prompt_tokens: int
    completion_tokens: int
    attempts: int
    seconds: float
    ok: bool


UsageSink = Callable[[Usage], None]

RECORDER_LIMIT = 10_000  # records waiting for the store; the oldest go first when it is full

Recorded = tuple[datetime, Usage]


class UsageRecorder:
    """The records of this process that wait for the usage store.

    Off until a store starts, so a process without one (a test, the import agent) keeps
    nothing. Bounded: a slow or missing database never grows the memory or slows an AI call.
    """

    def __init__(self, limit: int = RECORDER_LIMIT) -> None:
        self._pending: deque[Recorded] = deque(maxlen=limit)
        self._stores = 0

    @property
    def on(self) -> bool:
        return self._stores > 0

    def start(self) -> None:
        self._stores += 1

    def stop(self) -> None:
        self._stores = max(0, self._stores - 1)
        if not self.on:
            self._pending.clear()

    def add(self, usage: Usage) -> None:
        if self.on:
            self._pending.append((datetime.now(UTC), usage))

    def take(self) -> list[Recorded]:
        taken = []
        while self._pending:
            taken.append(self._pending.popleft())
        return taken

    def put_back(self, records: Sequence[Recorded]) -> None:
        """Return records that the store could not write. Newer records keep their place:
        when the recorder is full, the oldest of the returned ones are dropped."""
        room = self._pending.maxlen - len(self._pending)
        for record in reversed(records[-room:] if room > 0 else []):
            self._pending.appendleft(record)


recorder = UsageRecorder()


def log_usage(usage: Usage) -> None:
    logger.info(
        "ai_call feature=%s kind=%s model=%s ok=%s attempts=%d prompt_tokens=%d "
        "completion_tokens=%d seconds=%.2f",
        usage.feature,
        usage.kind,
        usage.model,
        usage.ok,
        usage.attempts,
        usage.prompt_tokens,
        usage.completion_tokens,
        usage.seconds,
    )
    recorder.add(usage)
