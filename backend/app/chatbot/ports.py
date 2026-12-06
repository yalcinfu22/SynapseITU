"""What the chatbot needs from other modules (Design Spec 4.5.4).

Only interfaces; the owners of the data write the adapters (R3). The method names are those of
the AI search ports (4.4), so one adapter serves both modules.
"""

from collections.abc import Sequence
from typing import Any, Protocol

from app.ai.tools import ToolSpec


class ChatTools(Protocol):
    """``ChatbotTools`` of WBS-10.3 (Furkan, #59)."""

    @property
    def definitions(self) -> Sequence[ToolSpec]: ...

    async def call(self, name: str, arguments: Any) -> dict[str, Any]: ...


class FeatureSwitch(Protocol):
    """The admin switches of WBS-2.2 (#84)."""

    async def is_on(self, feature: str) -> bool: ...


class Allowance(Protocol):
    """The monthly AI limit of WBS-11.1: reserve, then settle on success or release."""

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None: ...

    async def settle(self, reservation: str) -> None: ...

    async def release(self, reservation: str) -> None: ...
